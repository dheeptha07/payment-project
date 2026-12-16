package com.example.payments;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.CommandLineRunner;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class PaymentService implements CommandLineRunner {
 final JdbcTemplate db; final PasswordEncoder encoder;
 @Value("${ADMIN_EMAIL:admin@example.com}") String adminEmail;
 @Value("${ADMIN_PASSWORD:change-me-now}") String adminPassword;
 @Value("${DEMO_STARTING_BALANCE_CENTS:100000}") long startingBalance;
 PaymentService(JdbcTemplate db, PasswordEncoder encoder){this.db=db;this.encoder=encoder;}
 public void run(String... args){
   if(startingBalance < 0) throw new IllegalStateException("Starting balance cannot be negative");
   db.update("INSERT INTO users(id,email,password_hash,role) VALUES (?,?,?,'ADMIN') ON CONFLICT (email) DO NOTHING",UUID.randomUUID(),adminEmail.toLowerCase(Locale.ROOT),encoder.encode(adminPassword));
 }
 static ResponseStatusException error(HttpStatus s,String m){return new ResponseStatusException(s,m);}
 static String hash(String text){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8)));}catch(Exception e){throw new IllegalStateException(e);}}
 @Transactional public Map<String,Object> register(String email,String password){
   if(email==null || !email.matches("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$") || password==null || password.length()<8) throw error(HttpStatus.BAD_REQUEST,"Valid email and password of at least 8 characters required");
   UUID user=UUID.randomUUID(), account=UUID.randomUUID();
   try {db.update("INSERT INTO users(id,email,password_hash,role) VALUES (?,?,?,'USER')",user,email.trim().toLowerCase(Locale.ROOT),encoder.encode(password));} catch(DuplicateKeyException e){throw error(HttpStatus.CONFLICT,"Email already registered");}
   db.update("INSERT INTO accounts(id,user_id,balance_cents) VALUES (?,?,?)",account,user,startingBalance);
   return Map.of("accountId",account,"startingBalanceCents",startingBalance);
 }
 public Map<String,Object> login(String email,String password){
   if(email==null || password==null) throw error(HttpStatus.UNAUTHORIZED,"Invalid credentials");
   var users=db.queryForList("SELECT id,password_hash,role FROM users WHERE email=?",email.trim().toLowerCase(Locale.ROOT));
   if(users.isEmpty() || !encoder.matches(password,(String)users.get(0).get("password_hash"))) throw error(HttpStatus.UNAUTHORIZED,"Invalid credentials");
   String token=UUID.randomUUID().toString()+UUID.randomUUID(); UUID uid=(UUID)users.get(0).get("id");
   db.update("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (?,?,?)",hash(token),uid,java.sql.Timestamp.from(Instant.now().plusSeconds(86400)));
   return Map.of("token",token,"role",users.get(0).get("role"));
 }
 public Map<String,Object> auth(String authorization,boolean admin){
   if(authorization==null || !authorization.startsWith("Bearer ")) throw error(HttpStatus.UNAUTHORIZED,"Bearer token required");
   var rows=db.queryForList("SELECT u.id,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>now()",hash(authorization.substring(7)));
   if(rows.isEmpty()) throw error(HttpStatus.UNAUTHORIZED,"Invalid or expired session");
   if(admin && !rows.get(0).get("role").equals("ADMIN")) throw error(HttpStatus.FORBIDDEN,"Admin only"); return rows.get(0);
 }
 public Map<String,Object> account(UUID uid){ var rows=db.queryForList("SELECT id,balance_cents FROM accounts WHERE user_id=?",uid); if(rows.isEmpty()) throw error(HttpStatus.NOT_FOUND,"Account not found");return rows.get(0); }
 @Transactional public Map<String,Object> create(UUID uid, UUID recipient, long amount, String key){
   if(recipient==null || amount<=0 || amount>1000000000L || key==null || key.isBlank() || key.length()>128) throw error(HttpStatus.BAD_REQUEST,"Recipient, amount in cents, and idempotency key required");
   UUID sender=(UUID)account(uid).get("id"); if(sender.equals(recipient)) throw error(HttpStatus.BAD_REQUEST,"Cannot pay yourself");
   if(db.queryForObject("SELECT count(*) FROM accounts WHERE id=?",Long.class,recipient)==0) throw error(HttpStatus.NOT_FOUND,"Recipient not found");
   UUID id=UUID.randomUUID();
   int inserted=db.update("INSERT INTO payments(id,sender_id,recipient_id,amount_cents,idempotency_key,status) VALUES (?,?,?,?,?,'PENDING') ON CONFLICT(sender_id,idempotency_key) DO NOTHING",id,sender,recipient,amount,key);
   if(inserted==0){var old=db.queryForMap("SELECT id,recipient_id,amount_cents,status FROM payments WHERE sender_id=? AND idempotency_key=?",sender,key); if(!old.get("recipient_id").equals(recipient) || ((Number)old.get("amount_cents")).longValue()!=amount) throw error(HttpStatus.CONFLICT,"Idempotency key already used for a different payment"); return old;}
   db.update("INSERT INTO outbox(payment_id) VALUES (?)",id); return Map.of("id",id,"status","PENDING");
 }
 @Transactional public void settle(UUID id, double score, boolean flagged, String reason){
   var rows=db.queryForList("SELECT * FROM payments WHERE id=? FOR UPDATE",id); if(rows.isEmpty()) throw new IllegalArgumentException("Unknown payment"); var p=rows.get(0); if(!p.get("status").equals("PENDING")) return;
   if(flagged){db.update("UPDATE payments SET status='FLAGGED',fraud_score=?,reason=?,updated_at=now() WHERE id=?",score,reason,id);return;}
   UUID from=(UUID)p.get("sender_id"), to=(UUID)p.get("recipient_id"); long amount=((Number)p.get("amount_cents")).longValue();
   // Stable lock ordering prevents opposite-direction transfers from deadlocking.
   var locked=db.queryForList("SELECT id,balance_cents FROM accounts WHERE id IN (?,?) ORDER BY id FOR UPDATE",from,to);
   if(locked.size()!=2) throw new IllegalStateException("Account missing");
   long balance=locked.stream().filter(a->a.get("id").equals(from)).mapToLong(a->((Number)a.get("balance_cents")).longValue()).findFirst().orElseThrow();
   if(balance<amount){db.update("UPDATE payments SET status='DECLINED',fraud_score=?,reason='Insufficient funds',updated_at=now() WHERE id=?",score,id);return;}
   db.update("UPDATE accounts SET balance_cents=balance_cents-? WHERE id=?",amount,from);
   db.update("UPDATE accounts SET balance_cents=balance_cents+? WHERE id=?",amount,to);
   db.update("INSERT INTO ledger_entries(payment_id,account_id,amount_cents) VALUES (?,?,?),(?,?,?)",id,from,-amount,id,to,amount);
   db.update("UPDATE payments SET status='COMPLETED',fraud_score=?,updated_at=now() WHERE id=?",score,id);
 }
}
