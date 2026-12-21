(() => {
    'use strict';

    const THEMES = {
        dark: {
            background: '#0b1117', panel: '#101b26', grid: '#243a49', axis: '#526a7c',
            text: '#edf7fa', muted: '#a5becc', cyan: '#55e7ff', pink: '#ff5bd8', gold: '#ffc470',
            corridor: '#809dff29', boundary: '#819ee4', window: '#ffc47014',
            guide: '#c4e0ea9e', surfaceMesh: '#17283e48', traceHalo: '#102031aa',
        },
        light: {
            background: '#fff', panel: '#eef5fa', grid: '#dce6ee', axis: '#879daf',
            text: '#17334b', muted: '#4c647a', cyan: '#007e94', pink: '#b91b72', gold: '#8b5608',
            corridor: '#3e65d320', boundary: '#526dab', window: '#dd941225',
            guide: '#546a82aa', surfaceMesh: '#10274338', traceHalo: '#ffffffd9',
        },
    };
    const CAPTIONS = {
        en: {points: 'Points', candle: 'Candle number', window: 'Window', outliers: 'Outliers'},
        ru: {points: 'Пункты', candle: 'Номер свечи', window: 'Окно', outliers: 'Выбросы'},
    };
    const MONO_FONT = '"Fira Code", ui-monospace, monospace';
    const MATH_FONT = 'italic 16px KaTeX_Math, Georgia, serif';
    const TEXT_FONT = '12px system-ui, sans-serif';
    const RAMP = [[69, 54, 143], [57, 98, 181], [25, 167, 195],
        [100, 222, 195], [255, 197, 101], [253, 104, 161]];

    const clamp = (value, min, max) => Math.max(min, Math.min(value, max));
    const format = (value, lang) => {
        const label = String(Number(value.toFixed(2))).replace('-', '−');
        return lang === 'ru' ? label.replace('.', ',') : label;
    };

    function sinc(radius) {
        const t = Math.PI * radius;
        return t === 0 ? 1 : Math.sin(t) / t;
    }

    function prepare(canvas, theme) {
        const width = canvas.clientWidth;
        const height = canvas.clientHeight;
        const g = canvas.getContext('2d');
        if (!width || !height || !g) return null;

        const dpr = globalThis.devicePixelRatio || 1;
        const pixelWidth = Math.max(1, Math.round(width * dpr));
        const pixelHeight = Math.max(1, Math.round(height * dpr));
        if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
        if (canvas.height !== pixelHeight) canvas.height = pixelHeight;

        g.setTransform(pixelWidth / width, 0, 0, pixelHeight / height, 0, 0);
        g.lineCap = 'round';
        g.lineJoin = 'round';
        g.textBaseline = 'middle';
        g.setLineDash([]);
        g.fillStyle = theme.background;
        g.fillRect(0, 0, width, height);
        return {g, width, height, tickFont: `${width < 380 ? 10 : 11}px ${MONO_FONT}`};
    }

    function path(g, points, {stroke, width = 1, fill, close = Boolean(fill)}) {
        g.beginPath();
        const [x, y] = points[0];
        g.moveTo(x, y);
        for (let i = 1; i < points.length; i++) g.lineTo(points[i][0], points[i][1]);
        if (close) g.closePath();
        if (fill) {
            g.fillStyle = fill;
            g.fill();
        }
        if (stroke) {
            g.strokeStyle = stroke;
            g.lineWidth = width;
            g.stroke();
        }
    }

    function dot(g, [x, y], radius, color, border) {
        g.beginPath();
        g.arc(x, y, radius, 0, 2 * Math.PI);
        g.fillStyle = color;
        g.fill();
        if (border) {
            g.strokeStyle = border;
            g.lineWidth = 1.5;
            g.stroke();
        }
    }

    function label(g, value, x, y, font, color, align = 'center') {
        g.font = font;
        g.fillStyle = color;
        g.textAlign = align;
        g.fillText(value, x, y);
    }

    function gridStep(size) {
        const power = 10 ** Math.floor(Math.log10(size));
        return [1, 2, 2.5, 5, 10].find(step => step * power >= size) * power;
    }

    function flatScale(wave, values, data, height) {
        if (wave) return {min: -0.3, max: 1.1, ticks: [-0.2, 0, 0.2, 0.4, 0.6, 0.8, 1]};

        const low = Math.min(0, ...values, ...data.lo);
        const high = Math.max(6, ...values, ...data.hi);
        const step = gridStep((high - low) / (height < 240 ? 5 : 6));
        const min = Math.floor(low / step) * step;
        const max = Math.ceil(high / step) * step;
        const ticks = Array.from({length: Math.round((max - min) / step) + 1}, (_, i) => min + i * step);
        return {min, max, ticks};
    }

    function drawFlat(view, theme, state, wave, line, index) {
        if (!view || !line?.length || view.width < 100 || view.height < 95) return () => index;

        const {g, width, height, tickFont} = view;
        const {data, lang} = state;
        const words = CAPTIONS[lang] ?? CAPTIONS.en;
        const {min, max, ticks} = flatScale(wave, line, data, height);
        const tickLabels = ticks.map(value => format(value, lang));
        g.font = tickFont;
        const left = Math.max(34, 15 + Math.max(...tickLabels.map(value => g.measureText(value).width)));
        const right = width - 18;
        const top = 27;
        const bottom = height - 44;
        const last = line.length - 1;
        const x = i => left + (right - left) * i / last;
        const y = value => bottom - (bottom - top) * (value - min) / (max - min);
        const toPoints = numbers => Array.from(numbers, (value, i) => [x(i), y(value)]);
        const plotLine = toPoints(line);
        const pick = localX => Number.isFinite(localX)
            ? clamp(Math.round(last * (localX - left) / (right - left)), 0, last) : index;

        g.fillStyle = theme.panel;
        g.fillRect(left, top, right - left, bottom - top);
        if (!wave) {
            const start = clamp(index - Math.floor(state.w / 2), 0, line.length - state.w);
            const end = start + state.w - 1;
            const edge = (right - left) / last / 2;
            const from = Math.max(left, x(start) - edge);
            g.fillStyle = theme.window;
            g.fillRect(from, top, Math.min(right, x(end) + edge) - from, bottom - top);
        }

        const yEvery = Math.max(1, Math.ceil(17 * (ticks.length - 1) / (bottom - top)));
        ticks.forEach((value, i) => {
            if (i % yEvery !== 0 && value !== 0) return;
            const py = y(value);
            path(g, [[left, py], [right, py]], {stroke: value === 0 ? theme.axis : theme.grid});
            label(g, tickLabels[i], left - 8, py, tickFont, theme.muted, 'right');
        });
        const xTicks = wave ? [-4, -2, 0, 2, 4] : width < 380 ? [1, 25, 50, 75] : [1, 15, 30, 45, 60, 75];
        for (const value of xTicks) {
            const px = x(wave ? (value + 4) * last / 8 : value - 1);
            path(g, [[px, top], [px, bottom]], {stroke: theme.grid});
            label(g, format(value, lang), px, bottom + 12, tickFont, theme.muted);
        }
        g.lineWidth = 1;
        g.strokeStyle = theme.axis;
        g.strokeRect(left, top, right - left, bottom - top);
        label(g, wave ? 'z' : words.points, left, 12, wave ? MATH_FONT : TEXT_FONT, theme.muted, 'left');
        label(g, wave ? 'x' : words.candle, (left + right) / 2, height - 10,
            wave ? MATH_FONT : TEXT_FONT, theme.muted);

        if (wave) {
            path(g, [[left, y(0)], ...plotLine, [right, y(0)]], {fill: `${theme.cyan}24`});
        } else {
            const lower = toPoints(data.lo);
            const upper = toPoints(data.hi);
            path(g, [...lower, ...upper.slice().reverse()], {fill: theme.corridor});
            for (const edge of [lower, upper]) path(g, edge, {stroke: theme.boundary, width: 1.1});
            g.setLineDash([5, 4]);
            path(g, toPoints(data.m), {stroke: theme.gold, width: 1.6});
            g.setLineDash([]);
        }

        path(g, plotLine, {stroke: theme.cyan, width: 2});
        if (!wave) plotLine.forEach((point, i) => {
            const outlier = data.flags[i];
            dot(g, point, outlier ? 4.1 : 1.7, outlier ? theme.pink : theme.cyan,
                outlier ? theme.background : null);
        });

        const selected = plotLine[index];
        const color = wave || data.flags[index] ? theme.pink : theme.cyan;
        g.setLineDash([3, 5]);
        path(g, [[selected[0], top], [selected[0], bottom]], {stroke: theme.guide});
        g.setLineDash([]);
        dot(g, selected, 10, `${color}35`);
        dot(g, selected, 5.3, color, theme.background);

        const badge = wave ? `x = ${format(8 * index / last - 4, lang)}` : `${lang === 'ru' ? '№ ' : '#'}${index + 1}`;
        g.font = tickFont;
        const badgeWidth = g.measureText(badge).width + 13;
        const bx = clamp(selected[0], left + badgeWidth / 2, right - badgeWidth / 2);
        const by = clamp(selected[1] + (selected[1] < top + 36 ? 21 : -21), top + 12, bottom - 12);
        g.fillStyle = theme.background;
        g.fillRect(bx - badgeWidth / 2, by - 9, badgeWidth, 18);
        g.strokeStyle = color;
        g.lineWidth = 1;
        g.strokeRect(bx - badgeWidth / 2, by - 9, badgeWidth, 18);
        label(g, badge, bx, by, tickFont, theme.text);
        return pick;
    }

    function surfaceColor(value) {
        const position = clamp(value, 0, 1) * (RAMP.length - 1);
        const index = Math.min(Math.floor(position), RAMP.length - 2);
        const rgb = RAMP[index].map((component, i) =>
            Math.round(component + (RAMP[index + 1][i] - component) * (position - index)));
        return `rgb(${rgb.join(',')})`;
    }

    function projector(view, state, wave, columns, rows, min, max) {
        const angle = state.angle ?? -0.55;
        const tilt = clamp(state.elevation ?? 0.6, 0.23, 1.24);
        const c = Math.cos(angle);
        const s = Math.sin(angle);
        const rise = Math.sin(tilt);
        const run = Math.cos(tilt);
        const xSpan = wave ? 1.1 : 1.33;
        const ySpan = wave ? 1.1 : 0.96;
        const zSpan = wave ? 1.15 : 1.25;
        const midX = view.width / 2 + 5;
        const midY = view.height / 2 - 9;
        const zoom = Math.min(
            (view.width - 80) / (2 * (xSpan * Math.abs(c) + ySpan * Math.abs(s))),
            (view.height - 80) / (2 * rise * (xSpan * Math.abs(s) + ySpan * Math.abs(c)) + zSpan * run),
        );

        const point = (column, row, z) => {
            const x = (2 * column / columns - 1) * xSpan;
            const y = (1 - 2 * row / rows) * ySpan;
            const h = ((z - min) / (max - min) - 0.5) * zSpan;
            const depth = x * s + y * c;
            return [midX + zoom * (x * c - y * s), midY - zoom * (depth * rise + h * run),
                depth * run - h * rise];
        };
        return {point, frontRow: c >= 0 ? rows : 0, frontColumn: s >= 0 ? 0 : columns};
    }

    function axisLabeler(view, theme) {
        const {g, width, height} = view;
        const occupied = [];
        return (value, point, font, color) => {
            g.font = font;
            const rx = g.measureText(value).width / 2 + 3;
            const ry = font === MATH_FONT ? 9 : 8;
            const x = clamp(point[0], rx, width - rx);
            const y = clamp(point[1], ry, height - ry);
            if (occupied.some(box => Math.abs(x - box.x) < rx + box.rx && Math.abs(y - box.y) < ry + box.ry)) return;

            occupied.push({x, y, rx, ry});
            g.textAlign = 'center';
            g.strokeStyle = theme.background;
            g.lineWidth = 2.5;
            g.strokeText(value, x, y);
            label(g, value, x, y, font, color);
        };
    }

    function sideAxis(at, ticks, size, center, caption, math) {
        const from = at(0);
        const to = at(size);
        const middle = at(size / 2);
        const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
        const normal = [(from[1] - to[1]) / length, (to[0] - from[0]) / length];
        if (normal[0] * (middle[0] - center[0]) + normal[1] * (middle[1] - center[1]) < 0) {
            normal[0] *= -1;
            normal[1] *= -1;
        }
        const offset = (point, distance) => [point[0] + distance * normal[0], point[1] + distance * normal[1]];
        return {
            caption, math, title: offset(middle, 30),
            ticks: ticks.map(([i, value]) => [value, offset(at(i), 12)]),
        };
    }

    function drawSurface(view, theme, state, wave, grid, line, index) {
        if (!view || !grid?.length || view.width < 120 || view.height < 120) return;

        const {g, width, tickFont} = view;
        const {lang} = state;
        const words = CAPTIONS[lang] ?? CAPTIONS.en;
        const rows = grid.length - 1;
        const columns = grid[0].length - 1;
        const min = wave ? -0.25 : 0;
        const maximum = wave ? 1 : Math.max(1, ...grid.map(row => Math.max(...row)));
        const zStep = wave ? 0.5 : Math.ceil(maximum / (width < 360 ? 3 : 4));
        const max = wave ? 1 : Math.ceil(maximum / zStep) * zStep;
        const zTicks = Array.from({length: Math.round(max / zStep) + 1}, (_, i) => i * zStep);
        const {point, frontRow, frontColumn} = projector(view, state, wave, columns, rows, min, max);
        const xTicks = wave ? [[0, -4], [10, -2], [20, 0], [30, 2], [40, 4]]
            : [[0, 5], [10, 25], [20, 45], [30, 65], [35, 75]];
        const yTicks = wave ? xTicks.map(([i, value]) => [i, -value])
            : [[0, 1], [4, 2], [8, 3], [12, 4], [16, 5]];
        const corners = [[0, 0], [0, rows], [columns, rows], [columns, 0]];
        const floor = corners.map(([i, j]) => point(i, j, min));
        path(g, floor, {stroke: theme.axis, fill: theme.panel});
        for (const [i] of xTicks) path(g, [point(i, 0, min), point(i, rows, min)], {stroke: theme.grid});
        for (const [j] of yTicks) path(g, [point(0, j, min), point(columns, j, min)], {stroke: theme.grid});

        const leftCorner = floor.reduce((left, corner, i) => corner[0] < floor[left][0] - 0.01 ? i : left, 0);
        const [zi, zj] = corners[leftCorner];
        const top = point(zi, zj, max);
        path(g, [point(zi, zj, min), top], {stroke: theme.axis});
        for (const z of zTicks) {
            const [px, py] = point(zi, zj, z);
            path(g, [[px - 4, py], [px, py]], {stroke: theme.axis});
        }

        const mesh = Array.from(grid, (row, j) => Array.from(row, (value, i) => point(i, j, value)));
        const faces = [];
        for (let j = 0; j < rows; j++) {
            for (let i = 0; i < columns; i++) {
                const vertices = [mesh[j][i], mesh[j][i + 1], mesh[j + 1][i + 1], mesh[j + 1][i]];
                const value = (grid[j][i] + grid[j][i + 1] + grid[j + 1][i + 1] + grid[j + 1][i]) / 4;
                // Cells of this height field occupy separate regions of the x–y plane.
                const depth = point(i + 0.5, j + 0.5, min)[2];
                faces.push({depth, value, vertices});
            }
        }
        faces.sort((a, b) => b.depth - a.depth);
        for (const {vertices, value} of faces) {
            const scaled = (value - min) / (max - min);
            path(g, vertices, {fill: surfaceColor(wave ? scaled : Math.sqrt(scaled)),
                stroke: theme.surfaceMesh, width: 0.55});
        }

        const row = wave ? (4 - state.c) * rows / 8 : Math.round((state.k - 1) * 4);
        const selectedColumn = wave ? index : (state.w - 5) / 2;
        const trace = wave ? Array.from(line, (z, i) => point(i * columns / (line.length - 1), row, z)) : mesh[row];
        path(g, trace, {stroke: theme.traceHalo, width: 4.5});
        path(g, trace, {stroke: theme.text, width: 2});
        const selected = trace[selectedColumn];
        dot(g, selected, 10, `${theme.pink}60`);
        dot(g, selected, 5.1, theme.pink, theme.background);

        const center = point(columns / 2, rows / 2, min);
        const xAxis = sideAxis(i => point(i, frontRow, min), xTicks, columns, center, wave ? 'x' : words.window, wave);
        const yAxis = sideAxis(j => point(frontColumn, j, min), yTicks, rows, center, wave ? 'y' : 'k', true);
        const annotate = axisLabeler(view, theme);
        annotate(wave ? 'z' : words.outliers, [top[0], top[1] - 12], wave ? MATH_FONT : TEXT_FONT, theme.cyan);
        for (const axis of [xAxis, yAxis]) {
            annotate(axis.caption, axis.title, axis.math ? MATH_FONT : TEXT_FONT, theme.cyan);
        }
        for (const z of zTicks) {
            const [px, py] = point(zi, zj, z);
            const value = format(z, lang);
            g.font = tickFont;
            annotate(value, [px - 8 - g.measureText(value).width / 2, py], tickFont, theme.muted);
        }
        for (const axis of [xAxis, yAxis]) {
            for (const [value, position] of axis.ticks) annotate(format(value, lang), position, tickFont, theme.muted);
        }
    }

    globalThis.drawPlots = (flat, solid, state) => {
        const wave = state.mode === 'wave';
        const theme = state.light ? THEMES.light : THEMES.dark;
        const data = state.data;
        const line = wave ? data?.wave?.line ?? Array.from({length: 201}, (_, i) => sinc(Math.hypot(i / 25 - 4, state.c)))
            : data?.x;
        const grid = wave ? data?.wave?.surface ?? Array.from({length: 41}, (_, j) =>
            Array.from({length: 41}, (_, i) => sinc(Math.hypot(i / 5 - 4, 4 - j / 5)))) : data?.z;
        const index = clamp(Math.round(state.index), 0, (line?.length ?? 75) - 1);
        const pick = drawFlat(prepare(flat, theme), theme, state, wave, line, index);
        drawSurface(prepare(solid, theme), theme, state, wave, grid, line, index);
        return {pick};
    };
})();
