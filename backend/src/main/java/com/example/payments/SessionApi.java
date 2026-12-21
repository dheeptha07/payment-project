package com.example.payments;

import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class SessionApi {
  private final PaymentService payments;
  private final JdbcTemplate db;

  SessionApi(PaymentService payments, JdbcTemplate db) {
    this.payments = payments;
    this.db = db;
  }

  @PostMapping("/logout")
  public ResponseEntity<Void> logout(@RequestHeader(value="Authorization", required=false) String auth) {
    payments.auth(auth, false);
    db.update("DELETE FROM sessions WHERE token_hash=?", PaymentService.hash(auth.substring(7)));
    return ResponseEntity.noContent().build();
  }
}
