package com.example.fleetmcp;

import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.ai.tool.annotation.Tool;
import org.springframework.ai.tool.annotation.ToolParam;
import org.springframework.stereotype.Service;

@Service
public class FleetTools {

    private static final Pattern DEVICE_ID = Pattern.compile("srv-[a-z]-\\d{3}");

    private static final Map<String, DeviceStatus> DEVICES = Map.of(
            "srv-a-001", new DeviceStatus("srv-a-001", "rack-2U", "OK", List.of(), "2.4.1"),
            "srv-b-014", new DeviceStatus("srv-b-014", "rack-1U", "UNKNOWN",
                    List.of("Controller unreachable on port 443"), "2.3.9"),
            "srv-b-015", new DeviceStatus("srv-b-015", "rack-1U", "UNKNOWN",
                    List.of("Controller unreachable on port 443"), "2.3.9"),
            "srv-e-004", new DeviceStatus("srv-e-004", "blade", "CRITICAL",
                    List.of("Fan 3 failed", "Temperature above threshold"), "2.4.1"));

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
}