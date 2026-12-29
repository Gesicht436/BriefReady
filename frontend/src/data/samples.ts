export interface SampleEmail {
  id: 'website' | 'app' | 'design' | 'writing';
  label: string;
  projectTitle: string;
  body: string;
}

export const SAMPLE_EMAILS: SampleEmail[] = [
  {
    id: 'website',
    label: 'Website',
    projectTitle: 'Bakery website refresh',
    body: `Hi,

Can you build a modern 5-page website for our bakery quickly? We need a menu page and a contact form, and maybe a blog later. We don't need a shop or user logins. No blog, but add a photo gallery.

Launch no later than 15 May if possible. Pricing table details — see attached doc. Let's make it look like our competitor's site.

Attachments: bakery-menu.pdf, brand-notes.docx`,
  },
  {
    id: 'app',
    label: 'App',
    projectTitle: 'Clinic booking dashboard',
    body: `Hello team,

Could you design and develop an internal clinic dashboard with appointment scheduling and patient reminders? We also want basic analytics — you decide what charts make sense. We do not need insurance billing.

Please ship v2.0 before 2026-07-01. If budget allows, we want a WhatsApp portal too.

Attachments: clinic-workflow-sketch.png`,
  },
  {
    id: 'design',
    label: 'Design',
    projectTitle: 'Festival brand identity',
    body: `Hey,

We need a logo, two event posters, and a clean banner for our college tech fest. Something attractive and professional that feels modern.

We don't need flyers or merch mockups. All copy is still TBD — I will tell later. Target reveal next week!

Attachments: past-fest-photos.zip`,
  },
  {
    id: 'writing',
    label: 'Writing',
    projectTitle: 'Product launch copywriting',
    body: `Hi there,

Please write 4 blog posts and landing page copywriting for our budgeting tool. Keep the tone simple and friendly, without jargon.

Could you share the first draft by 30 Jun? Maybe add some social captions too, depending on how fast reviews go. Do we need SEO keywords?

Attachments: product-one-pager.pdf`,
  },
];

export const SLOT_LABELS: Record<string, string> = {
  deliverables: 'Deliverables',
  features: 'Features',
  pages: 'Pages',
  content_provider: 'Content provider',
  dates: 'Dates & timeline',
  definition_of_done: 'Definition of done',
  goal: 'Project goal',
  constraints: 'Constraints',
  responsibilities: 'Responsibilities',
  design_direction: 'Design direction',
  hosting_upkeep: 'Hosting & upkeep',
  budget: 'Budget',
  other: 'Other',
};
