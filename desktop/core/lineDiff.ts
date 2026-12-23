/**
 * The lines a text lost and gained, with a little of what stands around them: enough to read what an answer changed
 * in a note. The longest common run of lines, after what both begin and end with is set aside.
 */

export interface DiffLine {
  kind: 'same' | 'out' | 'in' | 'gap';
  text: string;
}

const AROUND = 2;
/** Lines on each side compared one by one; past this the whole middle is shown as replaced. */
const COMPARED = 1_200;

export function lineDiff(before: string, after: string): DiffLine[] {
  const a = before === '' ? [] : before.replace(/\r\n/g, '\n').replace(/\n$/, '').split('\n');
  const b = after === '' ? [] : after.replace(/\r\n/g, '\n').replace(/\n$/, '').split('\n');
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let end = 0;
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end += 1;
  const left = a.slice(start, a.length - end);
  const right = b.slice(start, b.length - end);
  const all: DiffLine[] = a.slice(0, start).map((text) => ({ kind: 'same', text }));
  if (left.length > COMPARED || right.length > COMPARED) {
    all.push(...left.map((text): DiffLine => ({ kind: 'out', text })), ...right.map((text): DiffLine => ({ kind: 'in', text })));
  } else {
    // longest[i][j]: how many lines left[i..] and right[j..] have in common, in order.
    const width = right.length + 1;
    const longest = new Uint16Array((left.length + 1) * width);
    for (let i = left.length - 1; i >= 0; i--) {
      for (let j = right.length - 1; j >= 0; j--) {
        longest[i * width + j] = left[i] === right[j] ? longest[(i + 1) * width + j + 1] + 1 : Math.max(longest[(i + 1) * width + j], longest[i * width + j + 1]);
      }
    }
    let i = 0;
    let j = 0;
    while (i < left.length || j < right.length) {
      if (i < left.length && j < right.length && left[i] === right[j]) {
        all.push({ kind: 'same', text: left[i] });
        i += 1;
        j += 1;
      } else if (j >= right.length || (i < left.length && longest[(i + 1) * width + j] >= longest[i * width + j + 1])) {
        all.push({ kind: 'out', text: left[i] });
        i += 1;
      } else {
        all.push({ kind: 'in', text: right[j] });
        j += 1;
      }
    }
  }
  all.push(...a.slice(a.length - end).map((text): DiffLine => ({ kind: 'same', text })));
  // Only what changed and the lines beside it; the rest is a gap.
  const near = all.map((_, at) => all.slice(Math.max(0, at - AROUND), at + AROUND + 1).some((one) => one.kind !== 'same'));
  const out: DiffLine[] = [];
  all.forEach((one, at) => {
    if (near[at]) out.push(one);
    else if (out.at(-1)?.kind !== 'gap') out.push({ kind: 'gap', text: '' });
  });
  return out.every((one) => one.kind === 'gap') ? [] : out;
}
