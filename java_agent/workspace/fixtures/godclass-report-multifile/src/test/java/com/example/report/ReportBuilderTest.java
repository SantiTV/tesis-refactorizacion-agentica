package com.example.report;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class ReportBuilderTest {

    private static final double EPS = 1e-9;

    @Test
    public void formatsTitleWithIndentAndCase() {
        ReportBuilder builder = new ReportBuilder();
        builder.indent = 3;
        builder.upperCaseTitle = true;
        assertEquals("   SALES", builder.formatTitle("sales"));
    }

    @Test
    public void formatsLineWithSeparator() {
        ReportBuilder builder = new ReportBuilder();
        builder.indent = 1;
        builder.separator = " :: ";
        String rendered = builder.formatLine(new ReportLine("item", 5.0));
        assertEquals(" item :: 5.0", rendered);
    }

    @Test
    public void accumulatesTotalAndAverage() {
        ReportBuilder builder = new ReportBuilder();
        builder.addLine(new ReportLine("a", 10.0));
        builder.addLine(new ReportLine("b", 20.0));
        builder.addLine(new ReportLine("c", 30.0));
        assertEquals(60.0, builder.total(), EPS);
        assertEquals(20.0, builder.average(), EPS);
        assertEquals(3, builder.getLines().size());
    }

    @Test
    public void averageIsZeroWithoutLines() {
        ReportBuilder builder = new ReportBuilder();
        assertEquals(0.0, builder.average(), EPS);
        assertEquals(0.0, builder.total(), EPS);
    }
}
