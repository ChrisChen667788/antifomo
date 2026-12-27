// Compare the CSS foreground to the composited background at the inside
// edges of a control. Sampling the browser PNG keeps gradients and tints.
export async function sampleContrast(p, png, width) {
  return await p.evaluate(
    async ({ data, width }) => {
      const img = new Image();
      img.src = "data:image/png;base64," + data;
      await img.decode();
      const canvas = document.createElement("canvas");
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(img, 0, 0);
      const lum = (color) =>
        [0.2126, 0.7152, 0.0722].reduce((total, w, i) => {
          const v = color[i] / 255;
          return (
            total +
            w * (v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4))
          );
        }, 0);
      const read = (x, y) =>
        lum(ctx.getImageData(Math.floor(x), Math.floor(y), 1, 1).data);
      const controls = [["density", ".af-density", width > 1240 ? 4.5 : 3]];
      if (width >= 820)
        controls.push(
          ["module", ".cu-page-heading .cu-heading-mark", 3],
          ["activePage", ".cu-sidebar .cu-nav-button[aria-current=page]", 4.5],
        );
      return controls.map(([name, selector, minimum]) => {
        const node = document.querySelector(selector);
        const rect = node.getBoundingClientRect();
        const x = rect.left + rect.width / 2;
        if (!rect.width || rect.top < 0 || rect.bottom > innerHeight)
          throw Error("Missing contrast sample " + name);
        ctx.fillStyle = getComputedStyle(node).color;
        ctx.fillRect(0, 0, 1, 1);
        const ink = read(0, 0);
        const ratio = Math.min(
          ...[rect.top + 3, rect.bottom - 3].flatMap((y) =>
            [rect.left + 10, x, rect.right - 10].map((x) => {
              const bg = read(x, y);
              return (Math.max(bg, ink) + 0.05) / (Math.min(bg, ink) + 0.05);
            }),
          ),
        );
        return { name, minimum, ratio: Math.floor(ratio * 100) / 100 };
      });
    },
    { data: png.toString("base64"), width },
  );
}
