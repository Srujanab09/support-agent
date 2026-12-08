package com.example.fleetmcp;

import java.util.List;

public record DeviceStatus(String deviceId, String model, String health,
                           List<String> activeAlerts, String firmware) {
}