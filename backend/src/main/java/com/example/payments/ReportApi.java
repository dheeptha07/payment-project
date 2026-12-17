package com.example.payments;

import java.util.Map;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/admin")
public class ReportApi {
  private final PaymentService payments;
  private final JdbcTemplate db;

  ReportApi(PaymentService payments, JdbcTemplate db) {
    this.payments = payments;
    this.db = db;
  }

  @GetMapping(value="/report-detailed.csv", produces="text/csv")
  public ResponseEntity<String> report(@RequestHeader(value="Authorization", required=false) String authorization) {
    payments.auth(authorization, true);
    var records = db.queryForList("""
      SELECT p.id AS payment_id, p.sender_id AS sender_account_id,
             p.recipient_id AS recipient_account_id, p.amount_cents AS amount_paise,
             p.status, p.fraud_score,
             CASE WHEN r.payment_id IS NOT NULL THEN r.original_reason
                  WHEN p.status='FLAGGED' THEN p.reason ELSE NULL END AS original_fraud_reason,
             p.reason AS current_reason, u.email AS reviewer_email,
             r.decision AS review_decision, r.outcome AS review_outcome,
             r.note AS review_note, p.created_at, r.created_at AS reviewed_at
      FROM payments p
      LEFT JOIN payment_reviews r ON r.payment_id=p.id
      LEFT JOIN users u ON u.id=r.reviewer_id
      ORDER BY p.created_at DESC, p.id DESC LIMIT 10000
      """);
    String[] columns = {"payment_id","sender_account_id","recipient_account_id","amount_paise",
        "status","fraud_score","original_fraud_reason","current_reason","reviewer_email",
        "review_decision","review_outcome","review_note","created_at","reviewed_at"};
    StringBuilder csv = new StringBuilder(String.join(",", columns)).append("\r\n");
    for (Map<String,Object> row : records) {
      for (int i=0; i<columns.length; i++) {
        if (i>0) csv.append(',');
        csv.append(CsvSupport.cell(row.get(columns[i])));
      }
      csv.append("\r\n");
    }
    return ResponseEntity.ok()
        .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=payments-detailed.csv")
        .header(HttpHeaders.CACHE_CONTROL, "no-store")
        .contentType(MediaType.parseMediaType("text/csv;charset=UTF-8"))
        .body(csv.toString());
  }
}
