import { Document, Font, Page, StyleSheet, Text, View } from '@react-pdf/renderer';
import type { ApprovalSummary, ScopeContent } from '../api/client';
import { SLOT_LABELS } from '../data/samples';

let fontsRegistered = false;

function ensurePdfFonts() {
  if (fontsRegistered) return;
  Font.register({
    family: 'SourceSerif4',
    fonts: [
      { src: '/fonts/SourceSerif4-Regular.ttf', fontWeight: 'normal', fontStyle: 'normal' },
      { src: '/fonts/SourceSerif4-SemiBold.ttf', fontWeight: 600, fontStyle: 'normal' },
      { src: '/fonts/SourceSerif4-Bold.ttf', fontWeight: 'bold', fontStyle: 'normal' },
      { src: '/fonts/SourceSerif4-Italic.ttf', fontWeight: 'normal', fontStyle: 'italic' },
    ],
  });
  Font.register({
    family: 'Inter',
    fonts: [
      { src: '/fonts/Inter-Regular.ttf', fontWeight: 'normal', fontStyle: 'normal' },
      { src: '/fonts/Inter-SemiBold.ttf', fontWeight: 600, fontStyle: 'normal' },
      { src: '/fonts/Inter-Bold.ttf', fontWeight: 'bold', fontStyle: 'normal' },
    ],
  });
  Font.register({
    family: 'IBMPlexMono',
    fonts: [
      { src: '/fonts/IBMPlexMono-Regular.ttf', fontWeight: 'normal', fontStyle: 'normal' },
      { src: '/fonts/IBMPlexMono-Medium.ttf', fontWeight: 500, fontStyle: 'normal' },
    ],
  });
  fontsRegistered = true;
}

export function scopePdfFilename(title: string, sequence: number): string {
  const slug =
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 48) || 'project';
  return `${slug}-scope-v${sequence}.pdf`;
}

const styles = StyleSheet.create({
  page: {
    backgroundColor: '#FFFFFF',
    padding: 40,
    paddingBottom: 56,
    fontFamily: 'Inter',
    fontSize: 9.5,
    color: '#1C1917',
    lineHeight: 1.5,
  },
  header: {
    borderBottomWidth: 1,
    borderBottomColor: '#E2DBD0',
    paddingBottom: 12,
    marginBottom: 16,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-end',
  },
  brand: {
    fontFamily: 'SourceSerif4',
    fontSize: 17,
    fontWeight: 'bold',
    color: '#1E1B4B',
  },
  tagline: {
    fontSize: 8,
    color: '#9A3412',
    marginTop: 2,
  },
  tag: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    color: '#57534E',
    textAlign: 'right',
  },
  title: {
    fontFamily: 'SourceSerif4',
    fontSize: 20,
    fontWeight: 'bold',
    color: '#1E1B4B',
    marginBottom: 6,
  },
  metaRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 16,
    backgroundColor: '#FAF8F5',
    borderWidth: 1,
    borderColor: '#E2DBD0',
    borderRadius: 6,
    padding: 9,
  },
  metaLabel: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7,
    color: '#635E58',
    textTransform: 'uppercase',
    marginBottom: 2,
  },
  metaVal: {
    fontFamily: 'IBMPlexMono',
    fontSize: 8,
    color: '#1C1917',
  },
  openBox: {
    backgroundColor: '#FEF1D6',
    borderWidth: 1,
    borderColor: '#B45309',
    borderRadius: 6,
    padding: 10,
    marginBottom: 16,
  },
  openTitle: {
    fontFamily: 'SourceSerif4',
    fontSize: 11,
    fontWeight: 'bold',
    color: '#78350F',
    marginBottom: 4,
  },
  openText: {
    fontSize: 8.5,
    color: '#78350F',
    marginBottom: 2,
  },
  section: {
    marginBottom: 14,
  },
  sectionTitle: {
    fontFamily: 'SourceSerif4',
    fontSize: 12.5,
    fontWeight: 'bold',
    color: '#1E1B4B',
    borderBottomWidth: 1,
    borderBottomColor: '#ECE6DD',
    paddingBottom: 3,
    marginBottom: 6,
  },
  itemRow: {
    marginBottom: 6,
    paddingLeft: 8,
    borderLeftWidth: 2,
    borderLeftColor: '#15803D',
  },
  itemRowExcl: {
    marginBottom: 6,
    paddingLeft: 8,
    borderLeftWidth: 2,
    borderLeftColor: '#B24322',
  },
  itemRowUnclear: {
    marginBottom: 6,
    paddingLeft: 8,
    borderLeftWidth: 2,
    borderLeftColor: '#B45309',
  },
  itemRowProposed: {
    marginBottom: 6,
    paddingLeft: 8,
    borderLeftWidth: 2,
    borderLeftColor: '#3730A3',
  },
  quote: {
    fontSize: 9.5,
    color: '#1C1917',
  },
  metaSmall: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.2,
    color: '#635E58',
    marginTop: 1,
  },
  approvalBox: {
    marginTop: 10,
    backgroundColor: '#E7F3EC',
    borderWidth: 1,
    borderColor: '#15803D',
    borderRadius: 6,
    padding: 10,
  },
  changesBox: {
    marginTop: 10,
    backgroundColor: '#FEF1D6',
    borderWidth: 1,
    borderColor: '#B45309',
    borderRadius: 6,
    padding: 10,
  },
  footer: {
    position: 'absolute',
    bottom: 24,
    left: 40,
    right: 40,
    borderTopWidth: 1,
    borderTopColor: '#E2DBD0',
    paddingTop: 6,
    fontSize: 7.5,
    color: '#635E58',
  },
});

function sourceLabel(src: string): string {
  if (src === 'CLIENT_LINK') return 'Client link';
  if (src === 'PASTED_REPLY') return 'Pasted by freelancer';
  return 'Client message';
}

export function ScopeDocument({
  content,
  approvals = [],
}: {
  content: ScopeContent;
  approvals?: ApprovalSummary[];
}) {
  ensurePdfFonts();
  const hasOpen = content.unclear_items.length > 0 || content.to_be_confirmed.length > 0;
  const latestApproval = approvals[0];

  return (
    <Document>
      <Page size="A4" style={styles.page}>
        <View style={styles.header}>
          <View>
            <Text style={styles.brand}>BriefReady</Text>
            <Text style={styles.tagline}>Don’t just ask. Let the client choose.</Text>
          </View>
          <View>
            <Text style={styles.tag}>SCOPE VERSION v{content.sequence}</Text>
            <Text style={styles.tag}>IMMUTABLE SNAPSHOT</Text>
          </View>
        </View>

        <Text style={styles.title}>{content.project_title}</Text>

        <View style={styles.metaRow}>
          <View>
            <Text style={styles.metaLabel}>Version ID</Text>
            <Text style={styles.metaVal}>
              v{content.sequence} ({content.version_id.slice(0, 8)})
            </Text>
          </View>
          <View>
            <Text style={styles.metaLabel}>Locked (UTC)</Text>
            <Text style={styles.metaVal}>{new Date(content.locked_at).toUTCString()}</Text>
          </View>
        </View>

        {/* Prominent open items callout */}
        {hasOpen && (
          <View style={styles.openBox} wrap={false}>
            <Text style={styles.openTitle}>
              Open items — NOT yet confirmed ({content.unclear_items.length + content.to_be_confirmed.length})
            </Text>
            {content.to_be_confirmed.length > 0 && (
              <Text style={styles.openText}>
                To be confirmed:{' '}
                {content.to_be_confirmed.map((s) => SLOT_LABELS[s] ?? s).join(' · ')}
              </Text>
            )}
            {content.unclear_items.length > 0 && (
              <Text style={styles.openText}>
                Unclear items listed below require client confirmation before work starts.
              </Text>
            )}
          </View>
        )}

        {/* Confirmed inclusions */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>
            Confirmed inclusions ({content.confirmed_inclusions.length})
          </Text>
          {content.confirmed_inclusions.length === 0 ? (
            <Text style={styles.quote}>To be confirmed</Text>
          ) : (
            content.confirmed_inclusions.map((it) => (
              <View key={it.id} style={styles.itemRow} wrap={false}>
                <Text style={styles.quote}>
                  {it.reworded_text ? `${it.reworded_text} (Proposed wording)` : `“${it.quote}”`}
                </Text>
                {it.reworded_text && (
                  <Text style={styles.metaSmall}>Client quote: “{it.quote}”</Text>
                )}
                <Text style={styles.metaSmall}>
                  {SLOT_LABELS[it.slot] ?? it.slot} · {sourceLabel(it.source)}
                </Text>
              </View>
            ))
          )}
        </View>

        {/* Confirmed exclusions */}
        {content.confirmed_exclusions.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>
              Confirmed exclusions ({content.confirmed_exclusions.length})
            </Text>
            {content.confirmed_exclusions.map((it) => (
              <View key={it.id} style={styles.itemRowExcl} wrap={false}>
                <Text style={styles.quote}>Exclude: “{it.quote}”</Text>
                <Text style={styles.metaSmall}>
                  {SLOT_LABELS[it.slot] ?? it.slot} · {sourceLabel(it.source)}
                </Text>
              </View>
            ))}
          </View>
        )}

        {/* Unclear items */}
        {content.unclear_items.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>
              Unclear — needs client confirmation ({content.unclear_items.length})
            </Text>
            {content.unclear_items.map((it) => (
              <View key={it.id} style={styles.itemRowUnclear} wrap={false}>
                <Text style={styles.quote}>“{it.quote}”</Text>
                <Text style={styles.metaSmall}>
                  {SLOT_LABELS[it.slot] ?? it.slot} · {it.reason}
                </Text>
              </View>
            ))}
          </View>
        )}

        {/* Separate Proposed by the freelancer section */}
        {content.proposed_by_freelancer.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>
              Proposed by the freelancer (not client-confirmed)
            </Text>
            {content.proposed_by_freelancer.map((p) => (
              <View key={p.id} style={styles.itemRowProposed} wrap={false}>
                <Text style={styles.quote}>{p.text}</Text>
                <Text style={styles.metaSmall}>
                  {SLOT_LABELS[p.slot] ?? p.slot} · Added by us
                </Text>
              </View>
            ))}
          </View>
        )}

        {/* Checklist */}
        {content.checklist.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Checklist</Text>
            {content.checklist.map((c, idx) => (
              <Text key={`${c.label}-${idx}`} style={styles.quote}>
                [{c.ticked ? 'x' : ' '}] {c.label}
                {c.source === 'ADDED_BY_US' ? ' (added by us)' : ''}
              </Text>
            ))}
          </View>
        )}

        {/* Files mentioned */}
        {content.files_mentioned.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Files mentioned (not reviewed)</Text>
            <Text style={styles.quote}>{content.files_mentioned.join(', ')}</Text>
          </View>
        )}

        {/* Latest approval decision if present */}
        {latestApproval && (
          <View
            style={
              latestApproval.decision === 'APPROVED' ? styles.approvalBox : styles.changesBox
            }
            wrap={false}
          >
            <Text style={styles.openTitle}>
              {latestApproval.decision === 'APPROVED'
                ? 'Decision: APPROVED'
                : 'Decision: CHANGES REQUESTED'}
            </Text>
            <Text style={styles.metaSmall}>
              {latestApproval.method === 'LINK'
                ? 'Submitted via client approval link (identity not verified)'
                : 'Recorded by the freelancer from pasted email reply'}{' '}
              · {new Date(latestApproval.created_at).toUTCString()}
            </Text>
            {latestApproval.comment && (
              <Text style={{ fontSize: 9, marginTop: 4 }}>{latestApproval.comment}</Text>
            )}
          </View>
        )}

        <Text style={styles.footer} fixed>
          BriefReady Scope v{content.sequence} ({content.version_id}) · Only quoted, unambiguous
          client statements are marked Confirmed.
        </Text>
      </Page>
    </Document>
  );
}
