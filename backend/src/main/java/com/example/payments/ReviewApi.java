package com.example.payments;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/admin/payments")
public class ReviewApi {
  private final PaymentService payments;
  private final ReviewService reviews;
  private final JdbcTemplate db;
  ReviewApi(PaymentService payments, ReviewService reviews, JdbcTemplate db) {
    this.payments = payments; this.reviews = reviews; this.db = db;
  }
  record ReviewRequest(String decision, String note) {}

  @PostMapping("/{id}/review")
  public Object review(@RequestHeader(value="Authorization",required=false) String auth,
                       @PathVariable UUID id, @RequestBody ReviewRequest request) {
    UUID reviewer = (UUID)payments.auth(auth, true).get("id");
    return reviews.review(id, reviewer, request.decision(), request.note());
  }

  @GetMapping("/{id}/reviews")
  public Object history(@RequestHeader(value="Authorization",required=false) String auth, @PathVariable UUID id) {
    payments.auth(auth, true);
    return db.queryForList("SELECT r.decision,r.outcome,r.note,r.original_reason,r.created_at,u.email AS reviewer_email " +
        "FROM payment_reviews r JOIN users u ON u.id=r.reviewer_id WHERE r.payment_id=? ORDER BY r.created_at DESC", id);
  }
}
