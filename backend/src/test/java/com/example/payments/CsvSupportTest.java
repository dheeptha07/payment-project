package com.example.payments;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;

class CsvSupportTest {
  @Test void quotesCommasAndQuotes() {
    assertEquals("\"hello, \"\"world\"\"\"", CsvSupport.cell("hello, \"world\""));
  }
  @Test void neutralizesFormulasAndLeadingWhitespace() {
    assertEquals("\"'=1+1\"", CsvSupport.cell("=1+1"));
    assertEquals("\"'  @cmd\"", CsvSupport.cell("  @cmd"));
    assertEquals("\"'\tcmd\"", CsvSupport.cell("\tcmd"));
  }
  @Test void handlesNullAndNumbers() {
    assertEquals("\"\"", CsvSupport.cell(null));
    assertEquals("\"100\"", CsvSupport.cell(100));
  }
}
