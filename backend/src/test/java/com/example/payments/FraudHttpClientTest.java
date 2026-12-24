package com.example.payments;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.ResourceAccessException;
import static org.junit.jupiter.api.Assertions.*;

class FraudHttpClientTest {
  @Test
  void acceptsAHealthyResponse() throws Exception {
    try (ServerSocket server = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
      server.setSoTimeout(3_000);
      ExecutorService executor = Executors.newSingleThreadExecutor();
      try {
        Future<?> peer = executor.submit(() -> {
          try (Socket socket = server.accept()) {
            socket.setSoTimeout(2_000);
            var reader = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.US_ASCII));
            String line;
            do { line = reader.readLine(); } while (line != null && !line.isEmpty());
            socket.getOutputStream().write(("HTTP/1.1 200 OK\r\nContent-Length: 2\r\n" +
                "Connection: close\r\n\r\nOK").getBytes(StandardCharsets.US_ASCII));
            socket.getOutputStream().flush();
          } catch (Exception error) { throw new RuntimeException(error); }
        });
        var client = FraudHttpClient.create("http://127.0.0.1:" + server.getLocalPort(), 1_000, 1_000);
        assertEquals("OK", client.get().uri("/").retrieve().body(String.class));
        peer.get(3, TimeUnit.SECONDS);
      } finally {
        executor.shutdownNow();
      }
    }
  }

  @Test
  void timesOutIfTheServiceAcceptsButDoesNotRespond() throws Exception {
    try (ServerSocket server = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
      server.setSoTimeout(3_000);
      CountDownLatch accepted = new CountDownLatch(1);
      CountDownLatch release = new CountDownLatch(1);
      ExecutorService executor = Executors.newSingleThreadExecutor();
      try {
        Future<?> peer = executor.submit(() -> {
          try (Socket socket = server.accept()) {
            accepted.countDown();
            release.await(8, TimeUnit.SECONDS);
          } catch (Exception error) { throw new RuntimeException(error); }
        });
        var client = FraudHttpClient.create("http://127.0.0.1:" + server.getLocalPort(), 1_000, 300);
        assertTimeoutPreemptively(Duration.ofSeconds(6), () ->
            assertThrows(ResourceAccessException.class, () -> client.get().uri("/").retrieve().body(String.class)));
        assertTrue(accepted.await(1, TimeUnit.SECONDS), "The fake service must accept the connection");
        release.countDown();
        peer.get(3, TimeUnit.SECONDS);
      } finally {
        release.countDown();
        executor.shutdownNow();
      }
    }
  }

  @Test
  void rejectsUnboundedTimeoutConfiguration() {
    assertThrows(IllegalArgumentException.class, () -> FraudHttpClient.create("http://localhost", 0, 1000));
    assertThrows(IllegalArgumentException.class, () -> FraudHttpClient.create("http://localhost", 1000, 0));
  }
}
