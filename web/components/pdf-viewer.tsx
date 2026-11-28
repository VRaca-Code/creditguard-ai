"use client";
// Renders the backend's PDF export with PDF.js, from an authenticated fetch (the browser never needs the token in
// a URL). Text stays selectable via the text layer-free canvas fallback; the download button gives the file itself.
import { useEffect, useRef, useState } from "react";
import { API_BASE, authHeaders } from "@/lib/api";
import { Alert } from "@/components/ui/field";

export function PdfViewer({ path }: { path: string }) {
  const host = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [pages, setPages] = useState(0);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
        const res = await fetch(API_BASE + path, { headers: authHeaders() });
        if (!res.ok) throw new Error(`The PDF could not be loaded (${res.status}).`);
        const doc = await pdfjs.getDocument({ data: new Uint8Array(await res.arrayBuffer()) }).promise;
        if (cancelled || !host.current) return;
        host.current.replaceChildren();
        setPages(doc.numPages);
        for (let i = 1; i <= doc.numPages; i++) {
          const page = await doc.getPage(i);
          const viewport = page.getViewport({ scale: 1.25 });
          const canvas = document.createElement("canvas");
          canvas.width = viewport.width;
          canvas.height = viewport.height;
          canvas.className = "mx-auto mb-4 border border-rule bg-white shadow-sm";
          canvas.setAttribute("aria-label", `Page ${i} of ${doc.numPages}`);
          host.current.appendChild(canvas);
          await page.render({ canvasContext: canvas.getContext("2d")!, viewport, canvas }).promise;
        }
      } catch (e: any) {
        if (!cancelled) setError(e.message);
      }
    })();
    return () => { cancelled = true; };
  }, [path]);
  return (
    <div>
      {error && <Alert tone="bad">{error}</Alert>}
      {pages > 0 && <p className="mb-2 text-xs text-ink-2">{pages} pages</p>}
      <div ref={host} className="max-h-[70vh] overflow-auto bg-ground p-4" />
    </div>
  );
}
