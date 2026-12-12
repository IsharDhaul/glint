import { afterEach, describe, expect, it } from "vitest";
import { arrivalMode, arrivals, draft, glides, travelsOn, travelsOnCompositionEnd } from "./draft";

afterEach(() => {
  draft.reset();
  arrivals.clear();
});

describe("the draft store", () => {
  it("starts empty, and the caret defaults to the end of the words", () => {
    expect(draft.get()).toEqual({ text: "", start: 0, end: 0 });
    draft.set("What protects");
    expect(draft.get()).toEqual({ text: "What protects", start: 13, end: 13 });
  });

  it("keeps a caret or a selection, clamped to the words", () => {
    draft.set("Adobe", 2, 4);
    expect(draft.get()).toEqual({ text: "Adobe", start: 2, end: 4 });
    draft.set("Adobe", 9, 12);
    expect(draft.get()).toEqual({ text: "Adobe", start: 5, end: 5 });
    draft.set("Adobe", 3, 1); // an end before the start is the start
    expect(draft.get()).toEqual({ text: "Adobe", start: 3, end: 3 });
    draft.caret(1);
    expect(draft.get()).toEqual({ text: "Adobe", start: 1, end: 1 });
  });

  it("tells its listeners about a change, once, and not about the same value", () => {
    let heard = 0;
    const off = draft.subscribe(() => heard++);
    draft.set("a");
    draft.set("a");
    draft.set("ab");
    draft.caret(1);
    off();
    draft.set("abc");
    expect(heard).toBe(3);
  });

  it("hands each change a new object, so React sees it", () => {
    draft.set("a");
    const before = draft.get();
    draft.set("ab");
    expect(draft.get()).not.toBe(before);
  });
});

describe("which input travels (MOTION.md §9a trigger)", () => {
  it("a printable character does, and a paste or a drop counts", () => {
    for (const inputType of ["insertText", "insertFromPaste", "insertFromDrop", "insertReplacementText"]) expect(travelsOn({ inputType, isComposing: false })).toBe(true);
  });

  it("not while an input method is composing; the composed text travels whole at compositionend", () => {
    expect(travelsOn({ inputType: "insertCompositionText", isComposing: true })).toBe(false);
    expect(travelsOn({ inputType: "insertText", isComposing: true })).toBe(false);
    expect(travelsOn({ inputType: "insertCompositionText", isComposing: false })).toBe(false);
    expect(travelsOnCompositionEnd("日本")).toBe(true);
    expect(travelsOnCompositionEnd("")).toBe(false);
    expect(travelsOnCompositionEnd(null)).toBe(false);
  });

  it("deleting, undo, a new line and formatting stay on Home", () => {
    for (const inputType of ["deleteContentBackward", "deleteContentForward", "deleteByCut", "historyUndo", "historyRedo", "insertLineBreak", "insertParagraph", "formatBold", ""])
      expect(travelsOn({ inputType, isComposing: false })).toBe(false);
  });
});

describe("the arrival's mode", () => {
  it("first with the sky moving, again after that, at once under reduced motion or on a still sky", () => {
    expect(arrivalMode({ still: false, arrivedBefore: false })).toBe("first");
    expect(arrivalMode({ still: false, arrivedBefore: true })).toBe("again");
    expect(arrivalMode({ still: true, arrivedBefore: false })).toBe("instant");
    expect(arrivalMode({ still: true, arrivedBefore: true })).toBe("instant");
  });

  it("the bar glides only with the sky moving, view transitions, and nothing over it; without view transitions the galaxy still plays", () => {
    expect(glides({ mode: "first", viewTransitions: true, covered: false })).toBe(true);
    expect(glides({ mode: "again", viewTransitions: true, covered: false })).toBe(true);
    expect(glides({ mode: "first", viewTransitions: false, covered: false })).toBe(false);
    expect(glides({ mode: "first", viewTransitions: true, covered: true })).toBe(false);
    expect(glides({ mode: "instant", viewTransitions: true, covered: false })).toBe(false);
    // The galaxy keys on the mode alone: without view transitions a first arrival is still "first".
    expect(arrivalMode({ still: false, arrivedBefore: false })).toBe("first");
  });

  it("start marks it pending with the bar it came from; land hands it over once", () => {
    arrivals.start("first", "ask", { width: 712 });
    expect(arrivals.get()).toEqual({ mode: "first", from: "ask", pending: true, glide: true, width: 712 });
    expect(arrivals.land()).toEqual({ mode: "first", from: "ask", pending: true, glide: true, width: 712 });
    expect(arrivals.get().pending).toBe(false);
    arrivals.clear();
    expect(arrivals.get()).toEqual({ mode: "instant", from: null, pending: false, glide: false, width: 0 });
  });

  it("an instant arrival never glides; a bar under the top bar can be told not to", () => {
    arrivals.start("instant", "ask");
    expect(arrivals.get().glide).toBe(false);
    arrivals.start("first", "ask", { glide: false });
    expect(arrivals.get().glide).toBe(false);
  });
});
