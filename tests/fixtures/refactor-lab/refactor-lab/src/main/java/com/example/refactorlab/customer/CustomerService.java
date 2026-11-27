package com.example.refactorlab.customer;

import java.util.Locale;

/**
 * Operaciones sobre perfiles de cliente. Un punto por unidad monetaria completa gastada;
 * al llegar a 1000 puntos el cliente pasa a VIP (y no lo pierde al canjear).
 */
public class CustomerService {

    public CustomerProfile register(String name, String email) {
        if (name == null || name.trim().isEmpty()) {
            throw new IllegalArgumentException("name is required");
        }
        if (email == null || !email.contains("@")) {
            throw new IllegalArgumentException("a valid email is required");
        }
        return new CustomerProfile(name.trim(), email.trim().toLowerCase(Locale.ROOT));
    }

    public void addPurchase(CustomerProfile profile, double amount) {
        requireProfile(profile);
        if (amount <= 0) {
            throw new IllegalArgumentException("amount must be positive");
        }
        profile.loyaltyPoints += (int) Math.floor(amount);
        if (profile.loyaltyPoints >= 1000) {
            profile.vip = true;
        }
    }

    public boolean redeemPoints(CustomerProfile profile, int points) {
        requireProfile(profile);
        if (points <= 0) {
            throw new IllegalArgumentException("points must be positive");
        }
        if (profile.loyaltyPoints < points) {
            return false;
        }
        profile.loyaltyPoints -= points;
        return true;
    }

    public void changeEmail(CustomerProfile profile, String newEmail) {
        requireProfile(profile);
        if (newEmail == null || !newEmail.contains("@")) {
            throw new IllegalArgumentException("a valid email is required");
        }
        profile.email = newEmail.trim().toLowerCase(Locale.ROOT);
    }

    public int pointsOf(CustomerProfile profile) {
        requireProfile(profile);
        return profile.loyaltyPoints;
    }

    public boolean isVip(CustomerProfile profile) {
        requireProfile(profile);
        return profile.vip;
    }

    public String displayLabel(CustomerProfile profile) {
        requireProfile(profile);
        return profile.name + " <" + profile.email + ">" + (profile.vip ? " [VIP]" : "");
    }

    private void requireProfile(CustomerProfile profile) {
        if (profile == null) {
            throw new IllegalArgumentException("profile is required");
        }
    }
}
