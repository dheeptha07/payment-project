package com.example.payments;

import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ReviewService {
  private final JdbcTemplate db;
  private final PaymentService payments;

  ReviewService(JdbcTemplate db, PaymentService payments) {
    this.db = db;
    this.payments = payments;
  }

  @Transactional
  public Map<String,Object> review(UUID paymentId, UUID reviewerId, String decision, String note) {
    if (!"APPROVE".equals(decision) && !"REJECT".equals(decision)) {
      throw PaymentService.error(HttpStatus.BAD_REQUEST, "Decision must be APPROVE or REJECT");
    }
    String safeNote = note == null ? "" : note.trim();
    if (safeNote.length() > 500) throw PaymentService.error(HttpStatus.BAD_REQUEST, "Note must be at most 500 characters");

    // Serialize reviewers and any redelivered worker message against the same row.
    var rows = db.queryForList("SELECT id,status,fraud_score,reason FROM payments WHERE id=? FOR UPDATE", paymentId);
    if (rows.isEmpty()) throw PaymentService.error(HttpStatus.NOT_FOUND, "Payment not found");
    var payment = rows.get(0);
    if (!"FLAGGED".equals(payment.get("status"))) {
      throw PaymentService.error(HttpStatus.CONFLICT, "Payment is no longer awaiting review");
    }
    String originalReason = (String) payment.get("reason");
    if ("REJECT".equals(decision)) {
      db.update("UPDATE payments SET status='REJECTED',reason='Rejected by admin',updated_at=now() WHERE id=?", paymentId);
    } else {
      // No money is reserved while flagged. Reuse settlement to recheck the
      // balance under account locks; all changes share this transaction.
      double score = payment.get("fraud_score") == null ? 0.0 : ((Number)payment.get("fraud_score")).doubleValue();
      db.update("UPDATE payments SET status='PENDING',reason=NULL,updated_at=now() WHERE id=?", paymentId);
      payments.settle(paymentId, score, false, "Approved by admin");
    }
    String outcome = db.queryForObject("SELECT status FROM payments WHERE id=?", String.class, paymentId);
    db.update("INSERT INTO payment_reviews(payment_id,reviewer_id,decision,outcome,note,original_reason) VALUES (?,?,?,?,?,?)",
        paymentId, reviewerId, decision, outcome, safeNote, originalReason);
    return Map.of("paymentId", paymentId, "decision", decision, "status", outcome);
  }
}
