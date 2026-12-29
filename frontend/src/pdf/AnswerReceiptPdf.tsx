import { Document, Font, Page, StyleSheet, Text, View } from '@react-pdf/renderer';
import type { ReceiptAnswerItem, SubmitClientAnswersResponse } from '../api/client';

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

const styles = StyleSheet.create({
  page: {
    backgroundColor: '#FFFFFF',
    padding: 40,
    fontFamily: 'Inter',
    fontSize: 10,
    color: '#1C1917',
    lineHeight: 1.5,
  },
  header: {
    borderBottomWidth: 1,
    borderBottomColor: '#E2DBD0',
    paddingBottom: 14,
    marginBottom: 18,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-end',
  },
  brand: {
    fontFamily: 'SourceSerif4',
    fontSize: 18,
    fontWeight: 'bold',
    color: '#1E1B4B',
  },
  tagline: {
    fontSize: 8.5,
    color: '#9A3412',
    marginTop: 2,
  },
  receiptTag: {
    fontFamily: 'IBMPlexMono',
    fontSize: 8,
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
  metaRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 18,
    backgroundColor: '#FAF8F5',
    borderWidth: 1,
    borderColor: '#E2DBD0',
    borderRadius: 6,
    padding: 10,
  },
  metaLabel: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    color: '#635E58',
    textTransform: 'uppercase',
    marginBottom: 2,
  },
  metaVal: {
    fontFamily: 'IBMPlexMono',
    fontSize: 8.5,
    color: '#1C1917',
  },
  item: {
    marginBottom: 12,
    paddingBottom: 10,
    borderBottomWidth: 1,
    borderBottomColor: '#ECE6DD',
  },
  questionText: {
    fontSize: 10,
    fontWeight: 600,
    color: '#1E1B4B',
    marginBottom: 4,
  },
  answerLabel: {
    fontSize: 10,
    color: '#14532D',
  },
  notSureLabel: {
    fontSize: 10,
    color: '#78350F',
  },
  kindTag: {
    fontFamily: 'IBMPlexMono',
    fontSize: 7.5,
    color: '#635E58',
    marginTop: 2,
  },
  footer: {
    position: 'absolute',
    bottom: 28,
    left: 40,
    right: 40,
    borderTopWidth: 1,
    borderTopColor: '#E2DBD0',
    paddingTop: 8,
    fontSize: 8,
    color: '#635E58',
  },
});

export function AnswerReceiptDocument({ receipt }: { receipt: SubmitClientAnswersResponse }) {
  ensurePdfFonts();
  const formattedTime = new Date(receipt.submitted_at).toUTCString();

  return (
    <Document>
      <Page size="A4" style={styles.page}>
        <View style={styles.header}>
          <View>
            <Text style={styles.brand}>BriefReady</Text>
            <Text style={styles.tagline}>Don’t just ask. Let the client choose.</Text>
          </View>
          <Text style={styles.receiptTag}>ANSWER RECEIPT</Text>
        </View>

        <Text style={styles.title}>{receipt.project_title}</Text>

        <View style={styles.metaRow}>
          <View>
            <Text style={styles.metaLabel}>Receipt ID</Text>
            <Text style={styles.metaVal}>{receipt.receipt_id}</Text>
          </View>
          <View>
            <Text style={styles.metaLabel}>Submitted (UTC)</Text>
            <Text style={styles.metaVal}>{formattedTime}</Text>
          </View>
        </View>

        {receipt.answers.map((ans: ReceiptAnswerItem, idx: number) => (
          <View key={ans.question_id} style={styles.item} wrap={false}>
            <Text style={styles.questionText}>
              {idx + 1}. {ans.question}
            </Text>
            <Text style={ans.kind === 'NOT_SURE' ? styles.notSureLabel : styles.answerLabel}>
              {ans.answer}
            </Text>
            <Text style={styles.kindTag}>
              {ans.kind === 'OPTION'
                ? 'Selected choice card'
                : ans.kind === 'TEXT'
                  ? 'Client typed response'
                  : 'Marked Not sure'}
            </Text>
          </View>
        ))}

        <Text style={styles.footer}>
          Copy for your records — this PDF is generated in your browser and is not imported back as
          evidence. Identity was not verified on submission.
        </Text>
      </Page>
    </Document>
  );
}
