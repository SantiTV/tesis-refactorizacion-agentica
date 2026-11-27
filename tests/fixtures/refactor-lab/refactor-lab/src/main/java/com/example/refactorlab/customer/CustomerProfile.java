package com.example.refactorlab.customer;

public class CustomerProfile {

    public String name;
    public String email;
    public int loyaltyPoints;
    public boolean vip;

    public CustomerProfile(String name, String email) {
        this.name = name;
        this.email = email;
        this.loyaltyPoints = 0;
        this.vip = false;
    }
}
