package com.example.demo.service;

import com.example.demo.model.Pedido;
import com.example.demo.model.Usuario;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class CheckoutServiceTest {

    private final CheckoutService service = new CheckoutService();

    @Test
    void checkoutValidoDeberiaPermitirProcesar() {
        Usuario usuario = new Usuario("Ana", "ana@example.com", 25);
        Pedido pedido = new Pedido("ana@example.com", 100.0);
        assertTrue(service.puedeProcesar(usuario, pedido));
    }

    @Test
    void emailsQueNoCoincidenDeberianFallar() {
        Usuario usuario = new Usuario("Ana", "ana@example.com", 25);
        Pedido pedido = new Pedido("otro@example.com", 100.0);
        assertFalse(service.puedeProcesar(usuario, pedido));
    }

    @Test
    void usuarioInvalidoDeberiaFallar() {
        Usuario usuario = new Usuario("Ana", "ana@example.com", 15); // menor de edad
        Pedido pedido = new Pedido("ana@example.com", 100.0);
        assertFalse(service.puedeProcesar(usuario, pedido));
    }
}
