package com.example.fleetmcp;

import org.springframework.ai.tool.ToolCallbackProvider;
import org.springframework.ai.tool.method.MethodToolCallbackProvider;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;

@SpringBootApplication
public class FleetmcpApplication {

    public static void main(String[] args) {
        SpringApplication.run(FleetmcpApplication.class, args);
    }

    @Bean
    ToolCallbackProvider fleetToolProvider(FleetTools tools) {
        return MethodToolCallbackProvider.builder().toolObjects(tools).build();
    }
}