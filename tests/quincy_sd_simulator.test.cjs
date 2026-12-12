const assert = require("node:assert/strict");
const { test } = require("node:test");
const { replay } = require("../scripts/quincy_sd_replay.js");

test("plays media in order and waits for a virtual button", () => {
    const flow = replay([
        [["P", "/a/intro.snd"], ["D", "/a/draw.pmd"], ["B", ""]],
        [["P", "/a/ending.snd"]],
    ]);
    assert.equal(flow.next().value.path, "/a/intro.snd");
    assert.equal(flow.next().value.path, "/a/draw.pmd");
    assert.equal(flow.next().value.kind, "button");
    assert.equal(flow.next("!Bj000000").value.kind, "button");
    assert.equal(flow.next("button").value.path, "/a/ending.snd");
    assert.equal(flow.next().done, true);
});

test("wrong card and tip keep the same quiz open, and the correct card draws", () => {
    const flow = replay([[
        ["P", "/a/question.snd"], ["C", "c"], ["a", "/a/right.snd"],
        ["b", "/a/wrong.snd"], ["c", "/a/letter.pmd"], ["e", "/a/tip.snd"],
    ]]);
    assert.equal(flow.next().value.path, "/a/question.snd");
    assert.equal(flow.next().value.expected, "!Bc000000");
    assert.equal(flow.next("!Aa000000").value.kind, "card");
    assert.equal(flow.next("!Bx000000").value.path, "/a/wrong.snd");
    assert.equal(flow.next().value.expected, "!Bc000000");
    assert.equal(flow.next("tip").value.path, "/a/tip.snd");
    assert.equal(flow.next().value.expected, "!Bc000000");
    assert.equal(flow.next("!Bc000000").value.path, "/a/right.snd");
    assert.equal(flow.next().value.path, "/a/letter.pmd");
    assert.equal(flow.next().done, true);
});

test("rejects unmodeled instructions without claiming a successful replay", () => {
    assert.throws(() => replay([[["d", "/x"]]]).next(), /d/);
});
