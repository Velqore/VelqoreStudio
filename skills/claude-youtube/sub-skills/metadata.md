# Metadata Sub-Skill

This sub-skill generates a complete, copy-paste-ready upload metadata package for a YouTube video — title variants, full description, tags, hashtags, chapters, thumbnail brief, card/end screen placement, publish settings, and a pre-publish SEO checklist. It serves as the final pre-publish gate, ensuring every SEO and discoverability element is optimised before the video goes live.

## Inputs Required

- **Video title** (string): working title (will be optimised)
- **Description** (string): draft description or bullet points of what the video covers
- **Content summary** (string): brief overview of the video's content and key points
- **Niche** (string): content category for keyword and audience targeting
- **Target keyword** (string): primary keyword the video should rank for
- **Video duration** (optional): total length for card/end screen timing calculations
- **Chapter timestamps** (optional): existing chapter markers to refine

## Reference Files to Load

- `references/seo-playbook.md`

## DataForSEO Research (When Available)

Validate metadata choices with live data:

1. **Tag optimization**: Run `kw_data_google_ads_search_volume` with all candidate tags to prioritise by real search volume.
2. **Keyword difficulty**: Use `dataforseo_labs_bulk_keyword_difficulty` to avoid tags where competition is too high for the channel's authority level.
3. **Title validation**: Run `serp_youtube_organic_live_advanced` with the primary keyword to check if the chosen title pattern aligns with what's currently ranking.

**Fallback:** If DataForSEO is unavailable, rely on keyword heuristics from the SEO playbook reference.

**Efficiency:** Typical metadata workflow costs ~$0.004 (2-3 API calls).

## Parallel Agents

Not required. Execute sequentially.

## Step-by-Step Execution

1. Load the SEO playbook reference file. Internalise title formulas, description structure, tag strategy, and all metadata best practices.
2. Analyse the target keyword and video entities (people, brands, games, events). Assess placement potential in titles and descriptions. Identify 2-3 secondary keywords and long-tail variations.
3. Generate 3 high-impact title variants: one search-optimised (keyword-forward, clear intent match), one browse-optimised (curiosity gap, emotional trigger, unresolved tension), and one hybrid (keyword present wrapped in compelling framing). All titles must be under 70 characters with critical hook words in the first 40 characters to avoid mobile truncation.
4. Write the full description (max 5000 characters). Structure it with:
   - Lines 1-2 (visible before "Show More", first 125 characters): Primary keyword front-loaded with an intriguing hook for YouTube/Google search indexers.
   - Paragraph 2: Core narrative context and value, naturally weaving secondary search queries and entities.
   - Paragraph 3 (The Comment Catalyst): A mandatory provocative, relatable, or polarizing question that drives viewers to comment (e.g., "Do you agree with this take? Let me know in the comments 👇").
   - Timestamps/chapters starting at 0:00.
   - Resources & channel links.
   - Tiered hashtags at the bottom.
5. Generate 12-18 search tags in priority order. Include exact target search queries, entity names, long-tail variations, and topical anchors. STRICTLY PROHIBIT dead filler tags (e.g., `video`, `short`, `clip`, `trending`). Total tag string must be under 500 characters.
6. Select 4-6 strategic hashtags using the 3-Tier Formula: 1 broad format/trend anchor, 2-3 niche authority tags, and 2 hyper-specific entity/topic tags.
7. Format chapters starting at 0:00 with a minimum of 3 chapters. If timestamps were provided, refine them. If not, create placeholder chapters based on the content summary.
8. Write a one-line thumbnail brief covering: subject/focal point, emotion/expression, text overlay (max 3-4 words), and dominant colour scheme.
9. Plan cards and end screens. Place cards at approximately 20% and 70% of video length. Recommend which video to link (related content or series next). Design end screen for the final 20 seconds with video suggestion and subscribe element.
10. Recommend publish settings: optimal day/time for the niche, audience setting (not made for kids), proper YouTube category (e.g. 24 Entertainment, 22 People/Blogs, 20 Gaming, 27 Education, 28 Science & Tech), and language.
11. Compile the pre-publish SEO checklist.

## Output Template

````markdown
## Upload Metadata Package: "[Working Title]"

**Target keyword**: [Primary keyword]
**Secondary keywords**: [Keyword 2], [Keyword 3]
**Primary Entities**: [Entity 1], [Entity 2]

---

### TITLE OPTIONS (3 variants)

| Type | Title | Chars | Viral Hook Angle |
|------|-------|-------|------------------|
| Search-optimised | [Keyword-forward, clear intent] | [N] | High search volume match |
| Browse-optimised | [Curiosity-driven, emotional tension] | [N] | Curiosity gap & CTR boost |
| Hybrid (recommended) | [Keyword + compelling emotional frame] | [N] | Search discoverability + Browse CTR |

**Recommendation**: Use [type] because [reasoning].

---

### FINAL DESCRIPTION (copy-paste ready)

```
[First 2 lines — visible before "Show More" / first 125 chars. Primary keyword in first 20 words. Immediate hook for search & browse preview.]

[Paragraph 2 — expanded context, key takeaways, entities and secondary keywords naturally woven in]

[COMMENT CATALYST — High-engagement question to trigger comment section debate:
"What's your take on this? Drop your thoughts below 👇"]

TIMESTAMPS:
0:00 Introduction
[MM:SS Chapter title]
[MM:SS Chapter title]
[MM:SS Chapter title]

RESOURCES MENTIONED:
- [Resource 1]: [link placeholder]
- [Resource 2]: [link placeholder]

CONNECT:
[Social link placeholders]

ABOUT THIS CHANNEL:
[1-2 sentence channel description boilerplate]

#hashtag1 #hashtag2 #hashtag3 #hashtag4 #hashtag5
```

**Character count**: [N] / 5000

---

### TAGS (copy-paste, comma-separated)

```
[exact target keyword], [variation 1], [entity 1], [entity 2], [long-tail 1], [long-tail 2], [related query 1], [related query 2], [broader niche term 1], [broader niche term 2], [channel name]
```

*(No dead filler tags included. All tags map directly to search queries and video entities.)*
**Character count**: [N] / 500

---

### TIERED HASHTAGS

```
#shorts #[nicheTag1] #[nicheTag2] #[entityTag1] #[entityTag2]
```

---

### CHAPTERS

```
0:00 Introduction
[MM:SS] [Chapter title — descriptive, keyword-aware]
[MM:SS] [Chapter title]
[MM:SS] [Chapter title]
[MM:SS] [Chapter title]
```

**Chapter count**: [N] (minimum 3 required)

---

### THUMBNAIL BRIEF

> **Subject**: [Who/what is the focal point]
> **Emotion**: [Expression or mood]
> **Text overlay**: [3-4 words max]
> **Dominant colours**: [2-3 colours, high contrast]
> **Composition**: [Left/right/center weighted, rule of thirds note]

---

### CARDS & END SCREENS

**Card 1** (at [MM:SS] — ~20% mark):
- Link to: "[Related video title]"
- CTA text: "[Teaser text]"
- Trigger: Place after [content moment that creates curiosity about related topic]

**Card 2** (at [MM:SS] — ~70% mark):
- Link to: "[Related video or playlist title]"
- CTA text: "[Teaser text]"
- Trigger: Place after [relevant content moment]

**End screen** (final 20 seconds, starts at [MM:SS]):
- Element 1: Best for viewer (video suggestion)
- Element 2: Subscribe button
- Verbal CTA: "[Exact words to say during end screen]"

---

### PUBLISH SETTINGS

| Setting | Value | Rationale |
|---------|-------|-----------|
| Publish day | [Day] | [Why — niche audience behaviour] |
| Publish time | [HH:MM timezone] | [Why — peak audience activity] |
| Audience | [Not made for kids / Made for kids] | |
| Category | [Category] | |
| Language | [Language] | |
| Visibility | [Public / Unlisted / Scheduled] | |
| Premiere | [Yes / No] | [Rationale] |

---

### PRE-PUBLISH SEO CHECKLIST

- [ ] Primary keyword in title (first 40 characters)
- [ ] Primary keyword in first 25 words of description
- [ ] Description under 5000 characters
- [ ] Timestamps start at 0:00 with minimum 3 chapters
- [ ] Tags under 500 characters total
- [ ] Custom thumbnail uploaded (not auto-generated)
- [ ] Hashtags in description body (not in title)
- [ ] Cards placed at ~20% and ~70% of video length
- [ ] End screen covers final 20 seconds
- [ ] End screen has video suggestion + subscribe element
- [ ] Subtitles/captions uploaded or auto-generated reviewed
- [ ] Audience setting correct (kids/not kids)
- [ ] Video category selected
- [ ] Verbal CTA matches end screen timing
````

## Quality Criteria

- All 3 title variants are genuinely distinct in strategy, not minor word swaps
- Primary keyword appears in the first 40 characters of every title variant
- Description places the primary keyword within the first 25 words naturally
- Description first 2 lines are compelling standalone (they appear before "Show More")
- Tags are in priority order: exact keyword first, then variations, then broad terms
- Tag total is under 500 characters — verified with a character count
- Description total is under 5000 characters — verified with a character count
- Chapters start at 0:00 and include at least 3 entries
- Hashtags are in description, never in the title
- Card placements reference specific content moments, not arbitrary timestamps
- End screen timing accounts for the actual video duration
- Thumbnail brief is specific enough for a designer to execute without questions
- Pre-publish checklist covers all items — none are omitted
- The entire package is copy-paste ready with no placeholder brackets remaining in the copy-paste sections (except link placeholders clearly marked)
