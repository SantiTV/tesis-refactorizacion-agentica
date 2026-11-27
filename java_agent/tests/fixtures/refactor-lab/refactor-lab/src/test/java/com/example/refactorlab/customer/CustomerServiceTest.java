package com.example.refactorlab.customer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class CustomerServiceTest {

    private final CustomerService service = new CustomerService();
    private final CustomerExporter exporter = new CustomerExporter();

    private CustomerProfile newCustomer() {
        return service.register("Ana Perez", "Ana@Example.com");
    }

    @Test
    void registerNormalizesNameAndEmail() {
        CustomerProfile profile = service.register("  Ana Perez ", " Ana@Example.COM ");
        assertEquals("Ana Perez <ana@example.com>", service.displayLabel(profile));
        assertEquals(0, service.pointsOf(profile));
        assertFalse(service.isVip(profile));
    }

    @Test
    void registerRejectsInvalidData() {
        assertThrows(IllegalArgumentException.class, () -> service.register(null, "a@b.com"));
        assertThrows(IllegalArgumentException.class, () -> service.register("  ", "a@b.com"));
        assertThrows(IllegalArgumentException.class, () -> service.register("Ana", null));
        assertThrows(IllegalArgumentException.class, () -> service.register("Ana", "no-at-sign"));
    }

    @Test
    void purchaseAddsOnePointPerWholeCurrencyUnit() {
        CustomerProfile profile = newCustomer();
        service.addPurchase(profile, 49.99);
        assertEquals(49, service.pointsOf(profile));
        service.addPurchase(profile, 0.5);
        assertEquals(49, service.pointsOf(profile));
        service.addPurchase(profile, 1.0);
        assertEquals(50, service.pointsOf(profile));
    }

    @Test
    void becomesVipAtExactlyOneThousandPoints() {
        CustomerProfile profile = newCustomer();
        service.addPurchase(profile, 999.0);
        assertFalse(service.isVip(profile));
        assertTrue(service.displayLabel(profile).endsWith(">"));
        service.addPurchase(profile, 1.0);
        assertTrue(service.isVip(profile));
        assertTrue(service.displayLabel(profile).endsWith("[VIP]"));
    }

    @Test
    void vipStatusIsKeptAfterRedeeming() {
        CustomerProfile profile = newCustomer();
        service.addPurchase(profile, 1200.0);
        assertTrue(service.redeemPoints(profile, 1100));
        assertEquals(100, service.pointsOf(profile));
        assertTrue(service.isVip(profile));
    }

    @Test
    void purchaseRejectsInvalidInput() {
        CustomerProfile profile = newCustomer();
        assertThrows(IllegalArgumentException.class, () -> service.addPurchase(profile, 0));
        assertThrows(IllegalArgumentException.class, () -> service.addPurchase(profile, -5));
        assertThrows(IllegalArgumentException.class, () -> service.addPurchase(null, 10));
    }

    @Test
    void redeemSucceedsWhenEnoughPointsAndFailsOtherwise() {
        CustomerProfile profile = newCustomer();
        service.addPurchase(profile, 100.0);
        assertTrue(service.redeemPoints(profile, 100));
        assertEquals(0, service.pointsOf(profile));
        assertFalse(service.redeemPoints(profile, 1));
        assertEquals(0, service.pointsOf(profile));
    }

    @Test
    void redeemRejectsInvalidInput() {
        CustomerProfile profile = newCustomer();
        assertThrows(IllegalArgumentException.class, () -> service.redeemPoints(profile, 0));
        assertThrows(IllegalArgumentException.class, () -> service.redeemPoints(profile, -1));
        assertThrows(IllegalArgumentException.class, () -> service.redeemPoints(null, 1));
    }

    @Test
    void changeEmailNormalizesAndValidates() {
        CustomerProfile profile = newCustomer();
        service.changeEmail(profile, " NEW@Example.com ");
        assertEquals("Ana Perez <new@example.com>", service.displayLabel(profile));
        assertThrows(IllegalArgumentException.class, () -> service.changeEmail(profile, "invalid"));
        assertThrows(IllegalArgumentException.class, () -> service.changeEmail(profile, null));
        assertThrows(IllegalArgumentException.class, () -> service.changeEmail(null, "a@b.com"));
        assertEquals("Ana Perez <new@example.com>", service.displayLabel(profile));
    }

    @Test
    void nullProfileIsRejectedByQueries() {
        assertThrows(IllegalArgumentException.class, () -> service.pointsOf(null));
        assertThrows(IllegalArgumentException.class, () -> service.isVip(null));
        assertThrows(IllegalArgumentException.class, () -> service.displayLabel(null));
    }

    @Test
    void exporterBuildsCsvLineReflectingCurrentState() {
        CustomerProfile profile = service.register("Perez, Ana", "ana@example.com");
        assertEquals("Perez  Ana,ana@example.com,0,false", exporter.toCsvLine(profile));
        service.addPurchase(profile, 1000.0);
        assertEquals("Perez  Ana,ana@example.com,1000,true", exporter.toCsvLine(profile));
    }

    @Test
    void exporterRejectsNullProfile() {
        assertThrows(IllegalArgumentException.class, () -> exporter.toCsvLine(null));
    }
}
