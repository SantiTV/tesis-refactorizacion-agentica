package com.example.demo.validation;

import com.example.demo.model.Pedido;

public class PedidoValidator {

    public boolean esValido(Pedido pedido) {
        if (pedido == null) {
            return false;
        }
        if (pedido.getMonto() <= 0) {
            return false;
        }
        // Validación de email duplicada (ver también UsuarioValidator.esValido)
        String email = pedido.getEmailComprador();
        if (email == null || email.trim().isEmpty()) {
            return false;
        }
        if (!email.contains("@") || !email.contains(".")) {
            return false;
        }
        if (email.startsWith("@") || email.endsWith("@")) {
            return false;
        }
        return true;
    }
}
