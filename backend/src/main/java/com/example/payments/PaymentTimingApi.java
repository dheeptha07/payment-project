package com.example.payments;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Database-derived elapsed times for recently completed demo payments. */
@RestController
@RequestMapping("/api/admin")
public class PaymentTimingApi {
  private final JdbcTemplate db;
  private final PaymentService payments;

  PaymentTimingApi(JdbcTemplate db, PaymentService payments) {
    this.db = db;
    this.payments = payments;
  }

  @GetMapping("/payment-timing")
  public Object paymentTiming(@RequestHeader(value="Authorization", required=false) String authorization) {
    payments.auth(authorization, true);
    // The sample contains payments currently marked COMPLETED whose most recent
    // update occurred in the last 7 days. FLAGGED/DECLINED/REJECTED/PENDING are excluded.
    return db.queryForMap("""
      SELECT count(*) AS sample_count,
        avg(elapsed_ms) AS mean_ms,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY elapsed_ms) AS p50_ms,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY elapsed_ms) AS p95_ms
      FROM (
        SELECT (extract(epoch FROM (updated_at-created_at)) * 1000)::double precision AS elapsed_ms
        FROM payments
        WHERE status='COMPLETED'
          AND updated_at >= now() - interval '7 days'
          AND updated_at <= now()
          AND updated_at >= created_at
      ) completed
      """);
  }
}
