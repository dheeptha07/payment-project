package com.example.payments;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

/** Admin-only counts by payment creation date, grouped using UTC days. */
@RestController
@RequestMapping("/api/admin")
public class FraudInsightsApi {
  private final JdbcTemplate db;
  private final PaymentService payments;
  FraudInsightsApi(JdbcTemplate db, PaymentService payments) {
    this.db = db;
    this.payments = payments;
  }

  @GetMapping("/fraud-insights")
  public Object insights(@RequestHeader(value="Authorization", required=false) String auth) {
    payments.auth(auth, true);
    // A review can change FLAGGED to a final status; the review record keeps
    // that payment in historical flagged counts and preserves its original reason.
    var daily = db.queryForList("""
      WITH days AS (
        SELECT generate_series(
          date_trunc('day', now() AT TIME ZONE 'UTC') - interval '6 days',
          date_trunc('day', now() AT TIME ZONE 'UTC'), interval '1 day'
        ) AS day_utc
      )
      SELECT to_char(days.day_utc, 'YYYY-MM-DD') AS day,
             count(p.id) AS total,
             count(p.id) FILTER (WHERE p.status = 'COMPLETED') AS completed,
             count(p.id) FILTER (WHERE p.status = 'FLAGGED' OR r.payment_id IS NOT NULL) AS flagged
      FROM days
      LEFT JOIN payments p
        ON p.created_at >= (days.day_utc AT TIME ZONE 'UTC')
       AND p.created_at < ((days.day_utc + interval '1 day') AT TIME ZONE 'UTC')
      LEFT JOIN payment_reviews r ON r.payment_id = p.id
      GROUP BY days.day_utc ORDER BY days.day_utc
      """);
    var reasons = db.queryForList("""
      SELECT coalesce(nullif(r.original_reason, ''), nullif(p.reason, ''), 'Unknown') AS reason,
             count(*) AS total
      FROM payments p LEFT JOIN payment_reviews r ON r.payment_id=p.id
      WHERE (p.status='FLAGGED' OR r.payment_id IS NOT NULL)
        AND p.created_at >= ((date_trunc('day', now() AT TIME ZONE 'UTC') - interval '6 days') AT TIME ZONE 'UTC')
        AND p.created_at < ((date_trunc('day', now() AT TIME ZONE 'UTC') + interval '1 day') AT TIME ZONE 'UTC')
      GROUP BY 1 ORDER BY total DESC, reason ASC
      """);
    return Map.of("timezone", "UTC", "daily", daily, "reasons", reasons);
  }
}
