package com.example.payments;

import org.springframework.context.annotation.*;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;

@Configuration
public class Security {
 @Bean SecurityFilterChain filter(HttpSecurity http) throws Exception { return http.csrf(c->c.disable()).authorizeHttpRequests(a->a.anyRequest().permitAll()).build(); }
 @Bean PasswordEncoder encoder(){ return new BCryptPasswordEncoder(); }
}
