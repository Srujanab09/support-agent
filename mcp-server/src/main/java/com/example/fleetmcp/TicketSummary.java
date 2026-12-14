package com.example.fleetmcp;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

/** What search_tickets may show: never the `expected` answer key. */
@JsonIgnoreProperties(ignoreUnknown = true)   // skip `expected` and any other extra fields
public record TicketSummary(
        String id,
        String subject,
        String body,
        @JsonProperty("device_ids") List<String> deviceIds,
        @JsonProperty("error_code") String errorCode) {
}
