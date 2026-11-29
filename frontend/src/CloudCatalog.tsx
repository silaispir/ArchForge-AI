import { useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ArrowUpRight, Cloud, Server } from 'lucide-react';
import { api } from './api';
import { useI18n } from './i18n';
import type { Architecture } from './model';

type Profile = 'small' | 'medium';
const external = new Set(['client', 'external_api', 'cdn', 'object_storage']);

export function CloudCatalog({ graph }: { graph: Architecture }) {
  const { t, formatLocale } = useI18n();
  const catalog = useQuery({ queryKey: ['pricing-catalog'], queryFn: api.pricingCatalog, staleTime: Infinity });
  const [hours, setHours] = useState(730);
  const [storage, setStorage] = useState(0);
  const [egress, setEgress] = useState(0);
  const [profiles, setProfiles] = useState<Record<string, Profile>>({});
  const nodes = graph.nodes.filter(node => !external.has(node.type));
  const quote = useMutation({
    mutationFn: () => api.price(graph, hours, storage, egress,
      Object.fromEntries(nodes.flatMap(node => profiles[node.id] ? [[node.id, profiles[node.id]]] : []))),
  });
  const prices = catalog.data;
  const estimate = quote.data;
  const money = new Intl.NumberFormat(formatLocale, { style: 'currency', currency: prices?.currency ?? 'USD' });
  const rate = new Intl.NumberFormat(formatLocale, { maximumFractionDigits: 9 });
  const fetched = prices && new Intl.DateTimeFormat(formatLocale, { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(prices.retrieved_at));
  function submit(event: FormEvent) {
    event.preventDefault();
    quote.mutate();
  }
  function setAmount(setter: (value: number) => void, value: number) {
    setter(Number.isFinite(value) ? value : 0);
    quote.reset();
  }
  return <div className="engineering-split">
    <form className="surface workload" onSubmit={submit}>
      <div className="panel-heading"><div><h2>{t('Cloud catalog comparison')}</h2><p>{t('Compare compute profiles and network and storage usage against sourced catalog rates.')}</p></div><Cloud size={17}/></div>
      <fieldset disabled={quote.isPending}>
        <label>{t('Operating hours')}<input type="number" min="0" max="744" step="any" value={hours}
          onChange={event => setAmount(setHours, event.currentTarget.valueAsNumber)} required/></label>
        <label>{t('Storage (GiB)')}<input type="number" min="0" max="51200" step="any" value={storage}
          onChange={event => setAmount(setStorage, event.currentTarget.valueAsNumber)} required/></label>
        <label>{t('Internet egress (GiB)')}<input type="number" min="0" max="1024" step="any" value={egress}
          onChange={event => setAmount(setEgress, event.currentTarget.valueAsNumber)} required/></label>
        {nodes.length > 0 && <details className="input-details cloud-profiles"><summary>{t('Compute profile')}</summary>
          {nodes.map(node => <label key={node.id}>{node.label} · {node.config.replicas}×
            <select value={profiles[node.id] ?? 'small'} onChange={event => {
              setProfiles({ ...profiles, [node.id]: event.currentTarget.value === 'medium' ? 'medium' : 'small' });
              quote.reset();
            }}><option value="small">{t('Small')} · 2 GiB</option><option value="medium">{t('Medium')} · 4 GiB</option></select>
          </label>)}
        </details>}
        <button type="submit" className="button primary" disabled={!prices}><Server size={15}/>
          {t(quote.isPending ? 'Calculating…' : 'Compare cloud costs')}</button>
      </fieldset>
      {quote.error && <p className="error-text" role="alert">{t(quote.error.message)}</p>}
    </form>
    <section className="surface engineering-card cloud-quote">
      <div className="panel-heading"><div><h2>{t('Cloud catalog')}</h2>
        <p>{prices && fetched ? t('Catalog {version} · retrieved {date}', { version: prices.version, date: fetched }) : t('Loading cloud catalog…')}</p>
      </div><Cloud size={17}/></div>
      {catalog.error && <p className="error-text" role="alert">{t(catalog.error.message)}</p>}
      {estimate && <div className="table-scroll">
        <table><thead><tr>
          {['Provider and region', 'Compute', 'Storage', 'Transfer', 'Total per month'].map(title => <th key={title}>{t(title)}</th>)}
        </tr></thead><tbody>{estimate.providers.map(provider => <tr key={provider.id}>
          <th scope="row">{provider.name} <small className="form-note">{provider.region}</small></th>
          <td>{money.format(provider.compute)}</td><td>{money.format(provider.storage)}</td><td>{money.format(provider.transfer)}</td>
          <td><strong className="quote-total">{money.format(provider.total)}</strong></td>
        </tr>)}</tbody></table>
      </div>}
      {estimate?.providers.map(provider => provider.items.length > 0 && <details className="experiment-assumptions" key={provider.id}>
        <summary>{provider.name} · {t('Compute')}</summary>
        <div className="table-scroll"><table><thead><tr>
          <th>{t('Component')}</th><th>SKU</th><th>{t('VM hours')}</th><th>{t('Monthly')}</th>
        </tr></thead><tbody>{provider.items.map(item => <tr key={item.node_id}>
          <th scope="row">{item.label}</th><td>{item.sku}</td><td>{rate.format(item.metered_hours)}</td><td>{money.format(item.subtotal)}</td>
        </tr>)}</tbody></table></div>
      </details>)}
      {prices && <>
        <details open={!estimate} className="experiment-assumptions"><summary>{t('Catalog sources')}</summary>
          <div className="table-scroll"><table><thead><tr><th>{t('Provider and region')}</th><th>SKU</th><th>{t('Catalog unit price')}</th></tr></thead>
            <tbody>{prices.providers.flatMap(provider => provider.skus.map(sku => <tr key={provider.id + ':' + sku.id}>
              <th scope="row">{provider.name} · {provider.region}</th>
              <td><a href={sku.source} target="_blank" rel="noreferrer">{sku.id} <ArrowUpRight size={12}/></a></td>
              <td>{rate.format(sku.rate)} USD / {t(sku.unit)}</td>
            </tr>))}</tbody>
          </table></div>
        </details>
        <details className="experiment-assumptions"><summary>{t('Estimation assumptions')}</summary>
          <ul>{prices.assumptions.map(line => <li key={line}>{t(line)}</li>)}</ul>
        </details>
      </>}
    </section>
  </div>;
}
