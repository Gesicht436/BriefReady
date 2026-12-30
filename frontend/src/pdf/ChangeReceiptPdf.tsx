import { Document, Font, Page, StyleSheet, Text, View } from '@react-pdf/renderer';
import type { ChangeReceipt } from '../api/client';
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

export function changeReceiptPdfFilename(title: string): string {
  const slug =
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 48) || 'project';
  return `${slug}-change-receipts.pdf`;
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
    marginBottom: 4,
  },
  subtitle: {
    fontFamily: 'IBMPlexMono',
    fontSize: 8,
    color: '#57534E',
    marginBottom: 16,
  },
  card: {
    borderWidth: 1,
    borderColor: '#E2DBD0',
    borderRadius: 6,
    padding: 10,
    marginBottom: 10,
    backgroundColor: '#FAF8F5',
  },
  cardTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 6,
  },
  badge: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    fontWeight: 500,
    color: '#1E1B4B',
  },
  decisionAccepted: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    fontWeight: 500,
    color: '#14532D',
  },
  decisionRejected: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    fontWeight: 500,
    color: '#7F1D1D',
  },
  decisionPending: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    fontWeight: 500,
    color: '#78350F',
  },
  label: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7,
    color: '#635E58',
    textTransform: 'uppercase',
    marginTop: 4,
    marginBottom: 1,
  },
  quote: {
    fontSize: 9.5,
    color: '#1C1917',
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

export function ChangeReceiptDocument({
  projectTitle,
  changes,
}: {
  projectTitle: string;
  changes: ChangeReceipt[];
}) {
  ensurePdfFonts();
  const generatedAt = new Date().toUTCString();

  return (
    <Document>
      <Page size="A4" style={styles.page}>
        <View style={styles.header}>
          <View>
            <Text style={styles.brand}>BriefReady</Text>
            <Text style={styles.tagline}>Don’t just ask. Let the client choose.</Text>
          </View>
          <View>
            <Text style={styles.tag}>CHANGE RECEIPTS</Text>
            <Text style={styles.tag}>{changes.length} RECORDED</Text>
          </View>
        </View>

        <Text style={styles.title}>{projectTitle}</Text>
        <Text style={styles.subtitle}>Generated {generatedAt}</Text>

        {changes.map((ch) => (
          <View key={ch.id} style={styles.card} wrap={false}>
            <View style={styles.cardTop}>
              <Text style={styles.badge}>
                {ch.outcome} · {SLOT_LABELS[ch.slot] ?? ch.slot} · vs v{ch.base_version_sequence}
              </Text>
              <Text
                style={
                  ch.decision === 'ACCEPTED'
                    ? styles.decisionAccepted
                    : ch.decision === 'REJECTED'
                      ? styles.decisionRejected
                      : styles.decisionPending
                }
              >
                {ch.decision}
              </Text>
            </View>

            {ch.old_quote && (
              <>
                <Text style={styles.label}>Locked quote (v{ch.base_version_sequence})</Text>
                <Text style={styles.quote}>“{ch.old_quote}”</Text>
              </>
            )}

            <Text style={styles.label}>
              New quote ({ch.polarity === 'EXCLUDE' ? 'Exclusion' : 'Inclusion'} · {ch.status})
            </Text>
            <Text style={styles.quote}>“{ch.new_quote}”</Text>

            <Text style={styles.label}>
              Recorded {new Date(ch.created_at).toUTCString()}
            </Text>
          </View>
        ))}

        <Text style={styles.footer} fixed>
          BriefReady Change Receipts · Accepting any change creates a new immutable scope version.
        </Text>
      </Page>
    </Document>
  );
}
