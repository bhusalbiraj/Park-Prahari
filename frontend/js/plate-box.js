// Touch & mouse click-and-drag box selector for manual number plate fallback (Stage 2c)

(function () {
  class PlateBoxSelector {
    constructor(canvas, onComplete) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.onComplete = onComplete || (() => {});
      this.img = null;
      this.startPt = null;
      this.endPt = null;
      this.isDrawing = false;
      this._bind();
      window.addEventListener("resize", () => this.render());
    }

    loadImage(url) {
      this.startPt = null;
      this.endPt = null;
      const img = new Image();
      img.onload = () => {
        this.img = img;
        this.render();
      };
      img.src = url;
    }

    _normPt(e) {
      const rect = this.canvas.getBoundingClientRect();
      return [
        Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width))),
        Math.max(0, Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height))),
      ];
    }

    _bind() {
      this.canvas.style.touchAction = "none";
      this.canvas.style.cursor = "crosshair";

      this.canvas.addEventListener("pointerdown", (e) => {
        if (!this.img) return;
        this.isDrawing = true;
        this.startPt = this._normPt(e);
        this.endPt = this.startPt;
        this.canvas.setPointerCapture(e.pointerId);
        this.render();
      });

      this.canvas.addEventListener("pointermove", (e) => {
        if (!this.isDrawing) return;
        this.endPt = this._normPt(e);
        this.render();
      });

      const finish = () => {
        if (!this.isDrawing || !this.startPt || !this.endPt) return;
        this.isDrawing = false;
        const x1 = Math.min(this.startPt[0], this.endPt[0]);
        const y1 = Math.min(this.startPt[1], this.endPt[1]);
        const x2 = Math.max(this.startPt[0], this.endPt[0]);
        const y2 = Math.max(this.startPt[1], this.endPt[1]);
        if (x2 - x1 > 0.015 && y2 - y1 > 0.015) {
          this.onComplete([
            Number(x1.toFixed(4)),
            Number(y1.toFixed(4)),
            Number(x2.toFixed(4)),
            Number(y2.toFixed(4)),
          ]);
        }
      };

      this.canvas.addEventListener("pointerup", finish);
      this.canvas.addEventListener("pointercancel", finish);
    }

    render() {
      if (!this.img) return;
      const parentW = this.canvas.parentElement ? this.canvas.parentElement.clientWidth : 640;
      const maxW = Math.max(240, Math.min(720, parentW || 640));
      const scale = maxW / Math.max(1, this.img.naturalWidth);
      this.canvas.width = Math.round(this.img.naturalWidth * scale);
      this.canvas.height = Math.round(this.img.naturalHeight * scale);
      this.ctx.drawImage(this.img, 0, 0, this.canvas.width, this.canvas.height);

      if (this.startPt && this.endPt) {
        const x = Math.min(this.startPt[0], this.endPt[0]) * this.canvas.width;
        const y = Math.min(this.startPt[1], this.endPt[1]) * this.canvas.height;
        const w = Math.abs(this.endPt[0] - this.startPt[0]) * this.canvas.width;
        const h = Math.abs(this.endPt[1] - this.startPt[1]) * this.canvas.height;
        this.ctx.fillStyle = "rgba(242, 182, 50, 0.22)";
        this.ctx.fillRect(x, y, w, h);
        this.ctx.strokeStyle = "#f2b632";
        this.ctx.lineWidth = 3;
        this.ctx.strokeRect(x, y, w, h);
      }
    }
  }

  window.PlateBoxSelector = PlateBoxSelector;
})();
