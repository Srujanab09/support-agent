package com.example.fleetmcp;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class FleetToolsTest {

    @TempDir
    Path tmp;

    FleetTools tools;

    @BeforeEach
    void setUp() throws IOException {
        Path file = tmp.resolve("tickets.jsonl");
        Files.writeString(file, """
                {"id":"T-001","subject":"Discovery fails for rack B","body":"DSC-101 on srv-b-014"}
                {"id":"T-008","subject":"Fan failure","body":"srv-e-004 went critical"}
                """);
        tools = new FleetTools(file.toString());
    }

    @Test
    void knownDeviceReturnsStatus() {
        assertEquals("CRITICAL", tools.getDevice("SRV-E-004").health());
    }

    @Test
    void badDeviceIdIsRejected() {
        assertThrows(IllegalArgumentException.class, () -> tools.getDevice("server two"));
    }

    @Test
    void unknownDeviceIsRejected() {
        assertThrows(IllegalArgumentException.class, () -> tools.getDevice("srv-z-999"));
    }

    @Test
    void searchFindsMatchingTickets() {
        List<String> hits = tools.searchTickets("fan failure");
        assertEquals(1, hits.size());
        assertTrue(hits.get(0).contains("T-008"));
    }

    @Test
    void blankQueryIsRejected() {
        assertThrows(IllegalArgumentException.class, () -> tools.searchTickets("  "));
    }
}


