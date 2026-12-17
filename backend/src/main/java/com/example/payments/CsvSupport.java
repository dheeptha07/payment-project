package com.example.payments;

final class CsvSupport {
  private CsvSupport() {}

  /** Quote CSV fields and neutralize spreadsheet formulas in text values. */
  static String cell(Object value) {
    String text = value == null ? "" : value.toString();
    if (value instanceof CharSequence && !text.isEmpty()) {
      String leadingTrimmed = text.stripLeading();
      char first = text.charAt(0);
      if (first == '\t' || first == '\r' || first == '\n' ||
          (!leadingTrimmed.isEmpty() && "=+-@".indexOf(leadingTrimmed.charAt(0)) >= 0)) {
        text = "'" + text;
      }
    }
    return "\"" + text.replace("\"", "\"\"") + "\"";
  }
}
