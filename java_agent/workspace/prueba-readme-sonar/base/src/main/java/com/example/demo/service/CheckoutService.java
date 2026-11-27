package com.example.demo.service;

import com.example.demo.model.Pedido;
import com.example.demo.model.Usuario;
import com.example.demo.validation.PedidoValidator;
import com.example.demo.validation.UsuarioValidator;

public class CheckoutService {

    private final UsuarioValidator usuarioValidator = new UsuarioValidator();
    private final PedidoValidator pedidoValidator = new PedidoValidator();

    public boolean puedeProcesar(Usuario usuario, Pedido pedido) {
        if (!usuarioValidator.esValido(usuario)) {
            return false;
        }
        if (!pedidoValidator.esValido(pedido)) {
            return false;
        }
        return usuario.getEmail().equalsIgnoreCase(pedido.getEmailComprador());
    }

    public boolean montoExcedeLimite(Pedido pedido, String moneda) {
        return pedido.getMonto() > 5000.0;
    }
}
