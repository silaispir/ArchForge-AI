import { NODE_CATALOG, type Analysis, type Architecture, type RunResult } from './model';
import { translate, type Locale } from './i18n';
import { findingText } from './findingText';

const escapeXml = (value: string) => value.replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;',
})[char] ?? char);

export const slug = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'architecture';

export function download(data: BlobPart, filename: string, type: string) {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.download = filename;
  link.href = url;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export function diagramSvg(graph: Architecture, showCaption = true) {
  const width = 188;
  const height = 80;
  const x0 = Math.min(0, ...graph.nodes.map(node => node.position.x)) - 40;
  const y0 = Math.min(0, ...graph.nodes.map(node => node.position.y)) - (showCaption ? 65 : 36);
  const w = Math.max(420, ...graph.nodes.map(node => node.position.x + width + 40 - x0));
  const h = Math.max(180, ...graph.nodes.map(node => node.position.y + height + 45 - y0));
  const scale = Math.min(1, 4096 / Math.max(w, h));
  const nodes = new Map(graph.nodes.map(node => [node.id, node]));
  const edges = graph.edges.map(edge => {
    const source = nodes.get(edge.source);
    const target = nodes.get(edge.target);
    if (!source || !target) return '';
    const vertical = source !== target && Math.abs(source.position.x - target.position.x) < width / 2
      && Math.abs(source.position.y - target.position.y) >= height;
    const direction = Math.sign(target.position.y - source.position.y);
    const a = source.position.x + (vertical ? width / 2 : width);
    const b = source.position.y + (vertical ? (direction > 0 ? height : 0) : height / 2);
    const c = target.position.x + (vertical ? width / 2 : 0);
    const d = target.position.y + (vertical ? (direction > 0 ? 0 : height) : height / 2);
    const curve = Math.max(25, Math.abs(vertical ? d - b : c - a) * 0.48);
    const path = vertical
      ? `M${a} ${b} C${a} ${b + direction * curve}, ${c} ${d - direction * curve}, ${c} ${d}`
      : source === target
        ? `M${a} ${b} C${a + 28} ${b}, ${a + 28} ${b - 62}, ${a} ${b - 62} H${c} C${c - 28} ${b - 62}, ${c - 28} ${d}, ${c} ${d}`
        : `M${a} ${b} C${a + curve} ${b}, ${c - curve} ${d}, ${c} ${d}`;
    const stroke = edge.config.mode === 'async' ? '#D9A76A' : '#807DB2';
    const label = edge.config.label || (edge.config.mode === 'feedback' ? 'Feedback' : '');
    return '<path d="' + path +
      '" stroke="' + stroke + '" fill="none" stroke-width="2" marker-end="url(#arrow)"' + (['async', 'feedback'].includes(edge.config.mode) ? ' stroke-dasharray="5 5"' : '') + '/>' +
      (label ? '<text x="' + (vertical ? a + 8 : (a + c) / 2) + '" y="' + ((b + d) / 2 - (source === target ? 66 : vertical ? 0 : 9)) +
        '" text-anchor="' + (vertical ? 'start' : 'middle') + '" fill="#B9C3D8" font-size="10">' + escapeXml(label) + '</text>' : '');
  }).join('');
  const boxes = graph.nodes.map(node => {
    const item = NODE_CATALOG[node.type];
    return '<g transform="translate(' + node.position.x + ' ' + node.position.y + ')"><title>' + escapeXml(node.label) + '</title>' +
      '<rect width="' + width + '" height="' + height + '" rx="9" fill="#151E2D" stroke="#344158"/>' +
      '<rect width="4" height="42" x="0" y="19" rx="2" fill="' + item.color + '"/>' +
      '<text x="16" y="29" fill="#E8EDF8" font-size="13" font-weight="600">' + escapeXml(node.label.slice(0, 22)) + '</text>' +
      '<text x="16" y="51" fill="' + item.color + '" font-size="11">' + escapeXml(item.name) + ' · ' + node.config.replicas + '×</text></g>';
  }).join('');
  return '<svg xmlns="http://www.w3.org/2000/svg" width="' + Math.ceil(w * scale) + '" height="' + Math.ceil(h * scale) +
    '" viewBox="' + [x0, y0, w, h].join(' ') + '" font-family="system-ui,sans-serif"><title>' + escapeXml(graph.name) + '</title>' +
    '<defs><pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#233045"/></pattern>' +
    '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10Z" fill="#807DB2"/></marker></defs>' +
    '<rect x="' + x0 + '" y="' + y0 + '" width="' + w + '" height="' + h + '" fill="#0B1019"/>' +
    '<rect x="' + x0 + '" y="' + y0 + '" width="' + w + '" height="' + h + '" fill="url(#grid)"/>' +
    (showCaption ? '<text x="' + (x0 + 23) + '" y="' + (y0 + 32) + '" fill="#E8EDF8" font-weight="600" font-size="16">' + escapeXml(graph.name) + '</text>' : '') +
    edges + boxes + '</svg>';
}

export async function exportPng(graph: Architecture) {
  const url = URL.createObjectURL(new Blob([diagramSvg(graph)], { type: 'image/svg+xml;charset=utf-8' }));
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const canvas = document.createElement('canvas');
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Image export is unavailable.');
    context.drawImage(img, 0, 0);
    const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!png) throw new Error('The browser could not encode the image.');
    download(png, slug(graph.name) + '.png', 'image/png');
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function markdownReport(graph: Architecture, analysis: Analysis, result?: RunResult, locale: Locale = 'en') {
  const t = (text: string) => translate(locale, text);
  const number = new Intl.NumberFormat(locale === 'tr' ? 'tr-TR' : 'en-US', { maximumFractionDigits: 3 });
  const plain = (value: string) => value.replace(/[\r\n]/g, ' ').replace(/[|#*<>]/g, '');
  const nodeLabels = new Map(graph.nodes.map(node => [node.id, plain(node.label)]));
  const identifiers = new Map(graph.nodes.map((node, index) => [node.id, 'n' + index]));
  const mermaid = ['flowchart LR',
    ...graph.nodes.map(node => '  ' + identifiers.get(node.id) + '["' + plain(node.label).replace(/"/g, "'") + '"]'),
    ...graph.edges.map(edge => '  ' + identifiers.get(edge.source) + ' --> ' + identifiers.get(edge.target))].join('\n');
  const rows = graph.nodes.map(node => '| ' + plain(node.label) + ' | ' + t(NODE_CATALOG[node.type].name) + ' | ' +
    node.config.replicas + ' | ' + node.config.capacity_rps + ' |');
  const findings = [...analysis.findings, ...analysis.security].map(finding => '- **' + t(finding.severity) + '** ' + plain(findingText(finding, graph, analysis, locale)));
  const summary = result?.summary;
  return [
    '# ' + plain(graph.name), '', '## ' + t('Architecture'), '', '```mermaid', mermaid, '```', '',
    '| ' + ['Component', 'Type', 'Replicas', 'Configured req/s per replica'].map(t).join(' | ') + ' |',
    '| --- | --- | ---: | ---: |', ...rows, '',
    '## ' + t('Graph analysis'), '', t('Critical path') + ' — ' + (analysis.critical_path.map(id => nodeLabels.get(id)).join(' → ') || t('Unavailable')),
    t('Configured critical path latency') + ' — ' + (analysis.critical_path_latency_ms == null ? t('Unavailable') : number.format(analysis.critical_path_latency_ms) + ' ms'), '',
    '## ' + t('Findings'), '', ...(findings.length ? findings : [t('Checks returned no findings.')]), '',
    '## ' + t('Cost assumptions'), '', t('Configured fixed compute estimate') + ' — ' + number.format(analysis.estimated_hourly_cost) + ' USD/' + t('hour') + '.', '',
    ...(summary ? ['## ' + t('Simulated performance'), '', translate(locale, '{arrivals} arrivals, {throughput} successful req/s, P95 {p95} ms.', {
      arrivals: number.format(summary.requests), throughput: number.format(summary.throughput_rps),
      p95: summary.p95_latency_ms == null ? '—' : number.format(summary.p95_latency_ms),
    }), ''] : []),
  ].join('\n');
}
