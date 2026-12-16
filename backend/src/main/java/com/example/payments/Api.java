package com.example.payments;
import java.util.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

@RestController @RequestMapping("/api")
public class Api {
 final PaymentService s; final JdbcTemplate db;
 Api(PaymentService s,JdbcTemplate db){this.s=s;this.db=db;}
 record Credentials(String email,String password){} record PaymentRequest(UUID recipientAccountId,String recipientEmail,long amountCents){}
 @PostMapping("/register") public Object register(@RequestBody Credentials c){return s.register(c.email(),c.password());}
 @PostMapping("/login") public Object login(@RequestBody Credentials c){return s.login(c.email(),c.password());}
 @GetMapping("/account") public Object account(@RequestHeader(value="Authorization",required=false) String a){return s.account((UUID)s.auth(a,false).get("id"));}
 @PostMapping("/payments") public Object pay(@RequestHeader(value="Authorization",required=false) String a,@RequestHeader(value="Idempotency-Key",required=false) String key,@RequestBody PaymentRequest p){UUID user=(UUID)s.auth(a,false).get("id"); UUID recipient=p.recipientAccountId(); if(p.recipientEmail()!=null && !p.recipientEmail().isBlank()){ if(recipient!=null) throw PaymentService.error(HttpStatus.BAD_REQUEST,"Provide an email or an account ID, not both"); var accounts=db.queryForList("SELECT a.id FROM accounts a JOIN users u ON u.id=a.user_id WHERE u.email=?",p.recipientEmail().trim().toLowerCase(Locale.ROOT)); if(accounts.isEmpty()) throw PaymentService.error(HttpStatus.NOT_FOUND,"No account found for that email"); recipient=(UUID)accounts.get(0).get("id"); } return s.create(user,recipient,p.amountCents(),key);}
 @GetMapping("/payments") public Object history(@RequestHeader(value="Authorization",required=false) String a){UUID id=(UUID)s.account((UUID)s.auth(a,false).get("id")).get("id");return db.queryForList("SELECT id,sender_id,recipient_id,amount_cents,status,fraud_score,reason,created_at FROM payments WHERE sender_id=? OR recipient_id=? ORDER BY created_at DESC LIMIT 100",id,id);}
 @GetMapping("/admin/payments") public Object all(@RequestHeader(value="Authorization",required=false) String a){s.auth(a,true);return db.queryForList("SELECT id,sender_id,recipient_id,amount_cents,status,fraud_score,reason,created_at FROM payments ORDER BY created_at DESC LIMIT 200");}
 @GetMapping("/admin/analytics") public Object analytics(@RequestHeader(value="Authorization",required=false) String a){s.auth(a,true);return db.queryForList("SELECT status,count(*) AS count,coalesce(sum(amount_cents),0) AS total_cents FROM payments GROUP BY status ORDER BY status");}
 @GetMapping(value="/admin/report.csv",produces="text/csv") public ResponseEntity<String> report(@RequestHeader(value="Authorization",required=false) String a){s.auth(a,true);var rows=db.queryForList("SELECT id,amount_cents,status,created_at FROM payments ORDER BY created_at DESC LIMIT 10000");StringBuilder b=new StringBuilder("id,amount_cents,status,created_at\n"); for(var row:rows)b.append(row.get("id")).append(',').append(row.get("amount_cents")).append(',').append(row.get("status")).append(',').append(row.get("created_at")).append('\n');return ResponseEntity.ok().header("Content-Disposition","attachment; filename=payments.csv").body(b.toString());}
}
