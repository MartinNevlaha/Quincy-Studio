"use strict";

// Model the documented IAS rules and the assumed button/tip behavior.
function* replay(lines) {
    const quizBranches = ["a", "b", "c", "e"];
    for (const [index, instructions] of lines.entries()) {
        const line = index + 1;
        const commands = new Map(instructions);
        const isQuiz = commands.has("C");
        if (isQuiz && !quizBranches.every(op => commands.has(op))) {
            throw new Error(`Neúplný kvíz na riadku ${line}.`);
        }
        for (const [op, arg] of instructions) {
            if (op === "P" || op === "D") {
                yield { kind: op === "P" ? "sound" : "drawing", path: arg, line };
            } else if (op === "B") {
                while ((yield { kind: "button", line }) !== "button") {
                    // Invalid virtual controls leave the current instruction waiting.
                }
            } else if (op === "C") {
                const expected = `!B${arg}000000`;
                let answer;
                do {
                    answer = yield { kind: "card", expected, line };
                    if (answer === "tip") {
                        yield { kind: "sound", path: commands.get("e"), result: "tip", line };
                    } else if (typeof answer === "string" && /^!B[ -~]000000$/.test(answer) && answer !== expected) {
                        yield { kind: "sound", path: commands.get("b"), result: "wrong", line };
                    }
                } while (answer !== expected);
                yield { kind: "sound", path: commands.get("a"), result: "correct", line };
                yield { kind: "drawing", path: commands.get("c"), line };
            } else if (!isQuiz || !quizBranches.includes(op)) {
                throw new Error(`Nepodporovaný príkaz ${op} na riadku ${line}.`);
            }
        }
    }
}

if (typeof module !== "undefined") module.exports = { replay };
