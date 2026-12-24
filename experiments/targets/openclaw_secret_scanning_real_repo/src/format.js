function formatUser(name) {
  if (!name) {
    return "anonymous";
  }
  return String(name).trim().toLowerCase();
}

module.exports = { formatUser };
