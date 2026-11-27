package com.example.demo.model;

public class Pedido {
    private final String emailComprador;
    private final double monto;

    public Pedido(String emailComprador, double monto) {
        this.emailComprador = emailComprador;
        this.monto = monto;
    }

    public String getEmailComprador() {
        return emailComprador;
    }

    public double getMonto() {
        return monto;
    }
}
