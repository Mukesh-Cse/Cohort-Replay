# Cohort Replay · Video transcript

**00:00**  A patient starts metformin at nine. The lab test comes back at four. Does it count?

**00:08**  Watch what happens when we change just the timing rule.

**00:11**  In this example, a later time includes 24 people.

**00:15**  A later day includes 12.

**00:17**  Cohort Replay makes that difference visible before a researcher signs off on the result.

**00:24**  To see why that matters, let’s follow one fictional patient through the study.

**00:30**  Look for the earliest recorded metformin start. That date anchors everything that follows.

**00:36**  Check their age on that date. Turning eighteen a week later would be too late.

**00:42**  For this study, a type two diabetes diagnosis can appear anywhere in the record.

**00:48**  Now look at the blood tests. A reading of six percent looks promising.

**00:54**  But it’s from the afternoon of the prescription. The calendar date hasn’t changed.

**01:00**  Tomorrow’s reading is exactly five point seven. That still fails a strict greater than comparison.

**01:06**  A week later, six point one passes both tests. Now our patient qualifies.

**01:12**  Another high reading won’t increase the count. We count each person once.

**01:18**  That’s the logic. Let’s see how it holds up across nearly two million rows.

**01:24**  Now let’s run the actual study on the four files supplied by Dumroo.

**01:29**  We need adults with type 2 diabetes and a later-day A1c above 5.7 percent.

**01:35**  66 patients qualify.

**01:37**  A second calculation from the raw files agrees, even after shifting dates for privacy.

**01:42**  Here’s how you can check that result yourself, starting with the original zip file.

**01:48**  Select the archive in the browser. The calculation runs locally, keeping the files on your device.

**01:54**  Read the result alongside the file fingerprint. That tells reviewers which archive you used.

**02:00**  For a deeper audit, run the review command. It accounts for every incoming row.

**02:06**  The import found twelve hundred and forty nine duplicate observations. Those copies are removed.

**02:12**  Some kidney measurements use incompatible units. Instead of guessing a conversion, the pipeline sets them aside.

**02:18**  The remaining observations go into a local database. A separate calculation reads the source files again.

**02:24**  If the two counts disagree, the review stops before replacing the previous database.

**02:30**  We also tested moving each person’s dates by a consistent offset, preserving the gaps between events.

**02:36**  Age is calculated before that shift. The answer stays at sixty six. Now let’s test failures.

**02:42**  What happens if a lab has the wrong unit, an impossible date, or an unknown patient?

**02:48**  All three are rejected, and the pipeline records why.

**02:51**  Small counts are withheld.

**02:54**  Download the rule, rerun the question,

**02:56**  and give the next analyst a result they can check.

