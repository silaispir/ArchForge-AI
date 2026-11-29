import { translate, type Locale } from './i18n';
import type { Analysis, Architecture, Finding } from './model';

const findingMessages: Record<string, string> = {
  dependency_cycle: 'Dependencies form a cycle. Mark intentional feedback separately.',
  unreachable: '{node} is unreachable from an entry point.',
  single_point_of_failure: '{node} is the only path from ingress to {count} downstream component(s).',
  high_fanout: '{node} has {count} direct dependencies.',
  public_storage: 'Move {node} behind a private network boundary.',
  missing_auth: 'Define an authentication boundary for {node}.',
  missing_rate_limit: 'Configure a rate limit for {node}.',
  auth_redundancy: 'Give {node} more than one replica.',
  client_dependency: '{target} is a client. Check the direction of the connection from {node}.',
  unencrypted_link: 'Enable transport encryption between {node} and {target}.',
};

export function findingText(finding: Finding, graph: Architecture, analysis: Analysis, locale: Locale) {
  if (locale === 'en' || !Object.hasOwn(findingMessages, finding.code)) return finding.detail;
  const [sourceId, targetId] = finding.nodes;
  const label = (id: string) => graph.nodes.find(node => node.id === id)?.label ?? id ?? '—';
  const count = finding.code === 'high_fanout'
    ? new Set(graph.edges.filter(edge => edge.source === sourceId && edge.config.mode !== 'feedback').map(edge => edge.target)).size
    : analysis.dependency_impact.find(item => item.node_id === sourceId)?.unreachable_if_removed ?? 0;
  return translate(locale, findingMessages[finding.code], { node: label(sourceId), target: label(targetId), count });
}
