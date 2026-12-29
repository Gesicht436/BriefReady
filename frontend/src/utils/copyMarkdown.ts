import type { ChecklistItem, ProjectDetail } from '../api/client';
import { SLOT_LABELS } from '../data/samples';

export function buildBriefMarkdown(project: ProjectDetail): string {
  const { analysis, checklist_items } = project;
  const active = analysis.items.filter((i) => !i.rejected && !i.clause_excluded);
  const inclusions = active.filter((i) => i.status === 'CONFIRMED' && i.polarity === 'INCLUDE');
  const exclusions = active.filter((i) => i.status === 'CONFIRMED' && i.polarity === 'EXCLUDE');
  const unclear = active.filter((i) => i.status === 'UNCLEAR');
  const activeChecklist = checklist_items.filter((c) => !c.removed);

  const lines: string[] = [`# ${project.title}`, ''];

  lines.push('## Confirmed inclusions');
  if (inclusions.length === 0) {
    lines.push('- To be confirmed');
  } else {
    for (const it of inclusions) {
      const slot = SLOT_LABELS[it.slot] ?? it.slot;
      if (it.reworded_text) {
        lines.push(`- **${it.reworded_text}** (${slot}, added by us)  \n  > "${it.quote}"`);
      } else {
        lines.push(`- > "${it.quote}" (${slot})`);
      }
    }
  }
  lines.push('');

  lines.push('## Confirmed exclusions');
  if (exclusions.length === 0) {
    lines.push('- None stated');
  } else {
    for (const it of exclusions) {
      lines.push(`- Exclude: > "${it.quote}" (${SLOT_LABELS[it.slot] ?? it.slot})`);
    }
  }
  lines.push('');

  lines.push('## Unclear — needs client confirmation');
  if (unclear.length === 0) {
    lines.push('- None');
  } else {
    for (const it of unclear) {
      lines.push(
        `- > "${it.quote}" (${SLOT_LABELS[it.slot] ?? it.slot}) — *${it.reason ?? 'Unclear'}*`,
      );
    }
  }
  lines.push('');

  lines.push('## To be confirmed (Missing)');
  if (analysis.missing.length === 0) {
    lines.push('- None');
  } else {
    for (const slot of analysis.missing) {
      lines.push(`- ${SLOT_LABELS[slot] ?? slot}: **To be confirmed**`);
    }
  }
  lines.push('');

  if (analysis.added_items.length > 0) {
    lines.push('## Added by us');
    for (const a of analysis.added_items) {
      lines.push(`- ${a.text} (${SLOT_LABELS[a.slot] ?? a.slot})`);
    }
    lines.push('');
  }

  lines.push('## Checklist');
  if (activeChecklist.length === 0) {
    lines.push('- No checklist items yet');
  } else {
    for (const c of activeChecklist) {
      lines.push(`- [${c.ticked ? 'x' : ' '}] ${c.label}`);
    }
  }
  lines.push('');

  if (analysis.files_mentioned.length > 0) {
    lines.push('## Files mentioned (not reviewed)');
    for (const f of analysis.files_mentioned) {
      lines.push(`- ${f}`);
    }
    lines.push('');
  }

  return lines.join('\n').trim() + '\n';
}

export function buildChecklistMarkdown(title: string, items: ChecklistItem[]): string {
  const active = items.filter((c) => !c.removed);
  const lines = [`# ${title} — Checklist`, ''];
  if (active.length === 0) {
    lines.push('- No checklist items yet');
  } else {
    for (const c of active) {
      const suffix = c.source === 'ADDED_BY_US' ? ' _(added by us)_' : '';
      lines.push(`- [${c.ticked ? 'x' : ' '}] ${c.label}${suffix}`);
    }
  }
  return lines.join('\n') + '\n';
}
