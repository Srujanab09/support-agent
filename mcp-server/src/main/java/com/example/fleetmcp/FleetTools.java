package com.example.fleetmcp;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.stream.Stream;

import org.springframework.ai.tool.annotation.Tool;
import org.springframework.ai.tool.annotation.ToolParam;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import tools.jackson.databind.json.JsonMapper;

@Service
public class FleetTools {

    private static final JsonMapper JSON = JsonMapper.builder().build();

    private static final Pattern DEVICE_ID = Pattern.compile("srv-[a-z]-\\d{3}");

    // Synthetic fleet data: no real product or company names
    private static final Map<String, DeviceStatus> DEVICES = Map.of(
            "srv-a-001", new DeviceStatus("srv-a-001", "rack-2U", "OK", List.of(), "2.4.1"),
            "srv-b-014", new DeviceStatus("srv-b-014", "rack-1U", "UNKNOWN",
                    List.of("Controller unreachable on port 443"), "2.3.9"),
            "srv-b-015", new DeviceStatus("srv-b-015", "rack-1U", "UNKNOWN",
                    List.of("Controller unreachable on port 443"), "2.3.9"),
            "srv-e-004", new DeviceStatus("srv-e-004", "blade", "CRITICAL",
                    List.of("Fan 3 failed", "Temperature above threshold"), "2.4.1"));

    private final Path ticketsFile;

    public FleetTools(@Value("${fleet.tickets-file:../data/tickets.jsonl}") String ticketsFile) {
        this.ticketsFile = Path.of(ticketsFile);
    }

    @Tool(name = "get_device",
          description = "Get the current health, active alerts and firmware version of one server by its device ID, for example srv-b-014.")
    public DeviceStatus getDevice(
            @ToolParam(description = "Device ID in the form srv-b-014") String deviceId) {
        String id = deviceId == null ? "" : deviceId.trim().toLowerCase();
        if (!DEVICE_ID.matcher(id).matches()) {
            throw new IllegalArgumentException("deviceId must look like srv-b-014");
        }
        DeviceStatus status = DEVICES.get(id);
        if (status == null) {
            throw new IllegalArgumentException("Unknown device: " + id);
        }
        return status;
    }

    @Tool(name = "search_tickets",
          description = "Search past support tickets by keywords in their subject and body. Returns up to 5 matches.")
    public List<TicketSummary> searchTickets(
            @ToolParam(description = "Keywords to match, for example 'fan failure'") String query) {
        if (query == null || query.isBlank() || query.length() > 200) {
            throw new IllegalArgumentException("query must be 1 to 200 characters");
        }
        List<String> words = Arrays.stream(query.toLowerCase().trim().split("\\s+")).toList();
        try (Stream<String> lines = Files.lines(ticketsFile)) {
            return lines.filter(line -> !line.isBlank())
                    .map(line -> JSON.readValue(line, TicketSummary.class))
                    .filter(t -> {
                        String text = (t.subject() + " " + t.body()).toLowerCase();
                        return words.stream().allMatch(text::contains);
                    })
                    .limit(5)
                    .toList();
        } catch (IOException e) {
            throw new UncheckedIOException("Cannot read tickets file " + ticketsFile, e);
        }
    }
}