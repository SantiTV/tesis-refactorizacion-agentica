package com.example.refactorlab.customer;

/** Exporta perfiles a una linea CSV: name,email,points,vip. */
public class CustomerExporter {

    public String toCsvLine(CustomerProfile profile) {
        if (profile == null) {
            throw new IllegalArgumentException("profile is required");
        }
        String safeName = profile.name.replace(",", " ");
        return safeName + "," + profile.email + "," + profile.loyaltyPoints + "," + profile.vip;
    }
}
