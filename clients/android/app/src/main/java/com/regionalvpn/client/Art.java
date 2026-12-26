package com.regionalvpn.client;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

/** Monoline symbols, sized in a 24-unit square. */
final class Art extends View {
    static final int POWER = 0, CLOCK = 1, PERSON = 2, EARTH = 3;
    private final int symbol;
    private final Paint pen = new Paint(Paint.ANTI_ALIAS_FLAG);
    public Art(Context context) { this(context, EARTH, 0xff103b37); }
    Art(Context context, int symbol, int color) {
        super(context);
        this.symbol = symbol;
        pen.setStyle(Paint.Style.STROKE);
        pen.setStrokeCap(Paint.Cap.ROUND);
        pen.setColor(color);
        pen.setStrokeWidth(1.9f);
    }

    @Override protected void onDraw(Canvas c) {
        super.onDraw(c);
        float side = Math.min(getWidth() - getPaddingLeft() - getPaddingRight(),
                getHeight() - getPaddingTop() - getPaddingBottom());
        c.translate((getWidth() - side) / 2, (getHeight() - side) / 2);
        c.scale(side / 24, side / 24);
        if (symbol == POWER) {
            c.drawLine(12, 2, 12, 11, pen);
            c.drawArc(3, 3.5f, 21, 21.5f, -54, 288, false, pen);
        } else if (symbol == CLOCK) {
            c.drawCircle(12, 12, 9, pen);
            c.drawLine(12, 7, 12, 12, pen);
            c.drawLine(12, 12, 16, 14, pen);
        } else if (symbol == PERSON) {
            c.drawCircle(12, 7, 4, pen);
            c.drawArc(4, 14, 20, 27, 180, 180, false, pen);
        } else {
            pen.setStrokeWidth(0.14f);
            c.rotate(28, 12, 12);
            c.drawCircle(12, 12, 11, pen);
            for (int i = 1; i <= 4; i++) {
                c.drawOval(12-i*2.4f, 1, 12+i*2.4f, 23, pen);
                c.drawOval(1, 12-i*2.4f, 23, 12+i*2.4f, pen);
            }
        }
    }
}
