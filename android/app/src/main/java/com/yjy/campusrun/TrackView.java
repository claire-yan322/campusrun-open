package com.yjy.campusrun;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;

import org.json.JSONArray;

import java.util.ArrayList;
import java.util.List;

/**
 * 轨迹预览：把 lat/lng 序列按包围盒等比铺到控件上，
 * 绿线是轨迹，橙点是打卡点，蓝色方块起点、红色三角终点。
 */
public class TrackView extends View {

    private final List<float[]> path = new ArrayList<>();      // 归一化后的 0..1 坐标
    private final List<float[]> marks = new ArrayList<>();
    private final Paint linePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint markPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint startPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint endPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint gridPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path p = new Path();
    private String caption = "还没预览";

    public TrackView(Context c) {
        super(c);
        init();
    }

    public TrackView(Context c, AttributeSet a) {
        super(c, a);
        init();
    }

    private void init() {
        linePaint.setStyle(Paint.Style.STROKE);
        linePaint.setStrokeWidth(6f);
        linePaint.setColor(0xFF1B7F3B);
        linePaint.setStrokeCap(Paint.Cap.ROUND);
        linePaint.setStrokeJoin(Paint.Join.ROUND);

        markPaint.setStyle(Paint.Style.FILL);
        markPaint.setColor(0xFFF0A500);

        startPaint.setStyle(Paint.Style.FILL);
        startPaint.setColor(0xFF2A5DB0);

        endPaint.setStyle(Paint.Style.FILL);
        endPaint.setColor(0xFFC7202A);

        gridPaint.setStyle(Paint.Style.STROKE);
        gridPaint.setStrokeWidth(1f);
        gridPaint.setColor(0x228C8477);
    }

    public void clear(String text) {
        path.clear();
        marks.clear();
        caption = text;
        invalidate();
    }

    /** data: bridge.preview_route 返回的 JSON。 */
    public void load(org.json.JSONObject o) {
        path.clear();
        marks.clear();
        try {
            JSONArray box = o.optJSONArray("box");
            if (box == null || box.length() < 4) {
                clear("没有可用轨迹");
                return;
            }
            double minLat = box.getDouble(0), minLng = box.getDouble(1);
            double maxLat = box.getDouble(2), maxLng = box.getDouble(3);
            double dLat = Math.max(1e-6, maxLat - minLat);
            double dLng = Math.max(1e-6, maxLng - minLng);
            double span = Math.max(dLat, dLng);

            JSONArray arr = o.optJSONArray("path");
            for (int i = 0; arr != null && i < arr.length(); i++) {
                JSONArray q = arr.optJSONArray(i);
                if (q == null || q.length() < 2) continue;
                path.add(new float[]{
                        (float) ((q.getDouble(1) - minLng) / span),
                        (float) ((q.getDouble(0) - minLat) / span)
                });
            }
            JSONArray ms = o.optJSONArray("marks");
            for (int i = 0; ms != null && i < ms.length(); i++) {
                JSONArray q = ms.optJSONArray(i);
                if (q == null || q.length() < 2) continue;
                marks.add(new float[]{
                        (float) ((q.getDouble(1) - minLng) / span),
                        (float) ((q.getDouble(0) - minLat) / span),
                        q.optInt(2, 0)
                });
            }
            caption = String.format(java.util.Locale.CHINA, "%s m · %s · %s 个点",
                    o.opt("distance"), o.optString("pace"), o.opt("points"));
            invalidate();
        } catch (Exception e) {
            clear("解析轨迹失败");
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int w = getWidth(), h = getHeight();
        int pad = 26;
        float side = Math.min(w, h) - pad * 2f;
        float ox = (w - side) / 2f;
        float oy = (h - side) / 2f;

        // 底板
        Paint bg = new Paint();
        bg.setColor(0xFFF7F3E8);
        canvas.drawRoundRect(new RectF(0, 0, w, h), 18f, 18f, bg);

        // 网格
        for (int i = 1; i < 4; i++) {
            float y = oy + side * i / 4f;
            canvas.drawLine(ox, y, ox + side, y, gridPaint);
            float x = ox + side * i / 4f;
            canvas.drawLine(x, oy, x, oy + side, gridPaint);
        }

        if (path.size() < 2) {
            Paint t = new Paint(Paint.ANTI_ALIAS_FLAG);
            t.setColor(0xFF8C8477);
            t.setTextSize(30f);
            t.setTextAlign(Paint.Align.CENTER);
            canvas.drawText(caption, w / 2f, h / 2f, t);
            return;
        }

        p.reset();
        for (int i = 0; i < path.size(); i++) {
            float x = ox + path.get(i)[0] * side;
            float y = oy + side - path.get(i)[1] * side;
            if (i == 0) p.moveTo(x, y);
            else p.lineTo(x, y);
        }
        canvas.drawPath(p, linePaint);

        // 打卡点
        for (float[] m : marks) {
            float x = ox + m[0] * side;
            float y = oy + side - m[1] * side;
            canvas.drawCircle(x, y, m[2] == 1 ? 12f : 8f, markPaint);
            if (m[2] == 1) {   // 必经点加个圈
                Paint ring = new Paint(Paint.ANTI_ALIAS_FLAG);
                ring.setStyle(Paint.Style.STROKE);
                ring.setStrokeWidth(3f);
                ring.setColor(0xFFC7202A);
                canvas.drawCircle(x, y, 16f, ring);
            }
        }

        // 起点 / 终点
        float sx = ox + path.get(0)[0] * side;
        float sy = oy + side - path.get(0)[1] * side;
        canvas.drawRect(sx - 9f, sy - 9f, sx + 9f, sy + 9f, startPaint);

        float[] last = path.get(path.size() - 1);
        float ex = ox + last[0] * side;
        float ey = oy + side - last[1] * side;
        Path tri = new Path();
        tri.moveTo(ex, ey - 13f);
        tri.lineTo(ex + 13f, ey + 10f);
        tri.lineTo(ex - 13f, ey + 10f);
        tri.close();
        canvas.drawPath(tri, endPaint);

        Paint cap = new Paint(Paint.ANTI_ALIAS_FLAG);
        cap.setColor(0xFF2C2620);
        cap.setTextSize(28f);
        canvas.drawText(caption, 18f, 34f, cap);
    }
}
