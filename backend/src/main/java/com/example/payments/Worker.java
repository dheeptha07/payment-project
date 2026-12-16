package com.example.payments;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.*;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.util.backoff.FixedBackOff;
import org.springframework.web.client.RestClient;
import org.apache.kafka.common.TopicPartition;

@Component
public class Worker {
 final JdbcTemplate db; final PaymentService service; final KafkaTemplate<String,String> kafka; final RestClient fraud;
 Worker(JdbcTemplate db,PaymentService service,KafkaTemplate<String,String> kafka,@Value("${FRAUD_URL:http://localhost:8000}") String url){this.db=db;this.service=service;this.kafka=kafka;this.fraud=RestClient.create(url);}
 @Scheduled(fixedDelay=3000) public void publish(){
   var rows=db.queryForList("SELECT id,payment_id FROM outbox WHERE published_at IS NULL ORDER BY id LIMIT 100");
   for(var row:rows){try{String id=row.get("payment_id").toString(); kafka.send("payment-requests",id,id).get(5,TimeUnit.SECONDS);db.update("UPDATE outbox SET published_at=now() WHERE id=?",row.get("id"));}catch(Exception e){break;}}
 }
 record FraudResponse(double score, boolean flagged, String reason){}
 @KafkaListener(topics="payment-requests") public void process(String message){
   UUID id=UUID.fromString(message); var p=db.queryForMap("SELECT amount_cents,status FROM payments WHERE id=?",id);
   if(!p.get("status").equals("PENDING")) return;
   var result=fraud.post().uri("/score").body(Map.of("amount_cents",p.get("amount_cents"))).retrieve().body(FraudResponse.class);
   if(result==null) throw new IllegalStateException("Fraud service returned no response");
   service.settle(id,result.score(),result.flagged(),result.reason());
 }
 @Bean DefaultErrorHandler errorHandler(KafkaTemplate<String,String> template){
   var recoverer=new DeadLetterPublishingRecoverer(template,(record,ex)->new TopicPartition(record.topic()+".DLT",record.partition()));
   recoverer.setFailIfSendResultIsError(true);
   return new DefaultErrorHandler(recoverer,new FixedBackOff(2000L,3L));
 }
}
