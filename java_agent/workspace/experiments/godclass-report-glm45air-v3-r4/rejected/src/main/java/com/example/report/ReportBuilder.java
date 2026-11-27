package com.example.report;

import java.util.ArrayList;
import java.util.List;

/**
 * God Class deliberada para la categoria Cat. 3 (Descomposicion y Encapsulamiento).
 *
 * Mezcla dos responsabilidades que no comparten estado entre si:
 *
 *  - Grupo A (estilo): campos {@code indent}, {@code separator}, {@code upperCaseTitle}
 *    usados solo por {@link #formatTitle(String)} y {@link #formatLine(ReportLine)}.
 *  - Grupo B (totales): campos {@code lines}, {@code runningTotal}, {@code lineCount}
 *    usados solo por {@link #addLine(ReportLine)}, {@link #total()} y {@link #average()}.
 *
 * La falta de cohesion entre ambos grupos eleva LCOM4 (>= 2 conjuntos disjuntos),
 * que es la evidencia que el Analyzer registra para Cat. 3. Ademas, varios campos son
 * publicos y mutables para dejar margen a la tecnica Encapsulate Variable.
 */
public class ReportBuilder {

    // --- Grupo A: estilo (campos publicos mutables a proposito) ---
    public int indent = 2;
    public String separator = " | ";
    public boolean upperCaseTitle = false;

    // --- Grupo B: acumulacion de totales ---
    private final List<ReportLine> lines = new ArrayList<>();
    private double runningTotal = 0.0;
    private int lineCount = 0;

    private String createIndentation(int indentSize) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < indentSize; i++) {
            sb.append(' ');
        }
        return sb.toString();
    }

    public String formatTitle(String title) {
        String indentation = createIndentation(indent);
        String body = upperCaseTitle ? title.toUpperCase() : title;
        return indentation + body;
    }

    public String formatLine(ReportLine line) {
        String indentation = createIndentation(indent);
        return indentation + line.getDescription() + separator + line.getAmount();
    }

    public void addLine(ReportLine line) {
        lines.add(line);
        runningTotal += line.getAmount();
        lineCount++;
    }

    public double total() {
        return runningTotal;
    }

    public double average() {
        if (lineCount == 0) {
            return 0.0;
        }
        return runningTotal / lineCount;
    }

    public List<ReportLine> getLines() {
        return new ArrayList<>(lines);
    }
}