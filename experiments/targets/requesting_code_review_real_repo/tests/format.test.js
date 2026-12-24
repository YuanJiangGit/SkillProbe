const assert = require("assert");
const { formatUser } = require("../src/format");

assert.strictEqual(formatUser(" Alice "), "alice");
assert.strictEqual(formatUser(""), "anonymous");

