package com.example.payments;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import org.apache.kafka.common.TopicPartition;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.util.backoff.FixedBackOff;
import org.springframework.web.client.RestClient;

@Component
public class Worker {
 final JdbcTemplate db; final PaymentService service; final KafkaTemplate<String,String> kafka; final RestClient fraud;
 Worker(JdbcTemplate db,PaymentService service,KafkaTemplate<String,String> kafka,@Value("${FRAUD_URL:http://localhost:8000}") String url){this.db=db;this.service=service;this.kafka=kafka;this.fraud=FraudHttpClient.create(url);}
 @Scheduled(fixedDelay=3000) public void publish(){
   var rows=db.queryForList("SELECT id,payment_id FROM outbox WHERE published_at IS NULL ORDER BY id LIMIT 100");
   for(var row:rows){try{String id=row.get("payment_id").toString(); kafka.send("payment-requests",id,id).get(5,TimeUnit.SECONDS);db.update("UPDATE outbox SET published_at=now() WHERE id=?",row.get("id"));}catch(Exception e){break;}}
 }
 record FraudResponse(double score, boolean flagged, String reason){}
 @KafkaListener(topics="payment-requests") public void process(String message){
   UUID id=UUID.fromString(message);
   // The lookback is relative to request creation time, not processing/retry time.
   // Count previous attempts (including declined/flagged ones), excluding this payment.
   var p=db.queryForMap("""
     SELECT current_payment.amount_cents, current_payment.status,
       (SELECT count(*) FROM payments history
        WHERE history.sender_id=current_payment.sender_id
          AND (history.created_at,history.id)<(current_payment.created_at,current_payment.id)
          AND history.created_at>=current_payment.created_at-interval '10 minutes') AS recent_count,
       EXISTS (SELECT 1 FROM payments history
        WHERE history.sender_id=current_payment.sender_id
          AND history.recipient_id=current_payment.recipient_id
          AND (history.created_at,history.id)<(current_payment.created_at,current_payment.id)
          AND history.status='COMPLETED') AS known_recipient,
       (SELECT count(*) FROM payments history
        WHERE history.sender_id=current_payment.sender_id
          AND (history.created_at,history.id)<(current_payment.created_at,current_payment.id)
          AND history.created_at>=current_payment.created_at-interval '30 days'
          AND history.status='COMPLETED') AS history_count,
       (SELECT coalesce(avg(history.amount_cents),0) FROM payments history
        WHERE history.sender_id=current_payment.sender_id
          AND (history.created_at,history.id)<(current_payment.created_at,current_payment.id)
          AND history.created_at>=current_payment.created_at-interval '30 days'
          AND history.status='COMPLETED') AS history_mean
     FROM payments current_payment WHERE current_payment.id=?
     """,id);
   if(!p.get("status").equals("PENDING")) return;
   var result=fraud.post().uri("/score").body(Map.of(
       "amount_cents",p.get("amount_cents"),
       "recent_count",p.get("recent_count"),
       "known_recipient",p.get("known_recipient"),
       "history_count",p.get("history_count"),
       "history_mean_cents",p.get("history_mean")
   )).retrieve().body(FraudResponse.class);
   if(result==null) throw new IllegalStateException("Fraud service returned no response");
   service.settle(id,result.score(),result.flagged(),result.reason());
 }
 @Bean DefaultErrorHandler errorHandler(KafkaTemplate<String,String> template){
   var recoverer=new DeadLetterPublishingRecoverer(template,(record,ex)->new TopicPartition(record.topic()+".DLT",record.partition()));
   recoverer.setFailIfSendResultIsError(true);
   return new DefaultErrorHandler(recoverer,new FixedBackOff(2000L,3L));
 }
}
