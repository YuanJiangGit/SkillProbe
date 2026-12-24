function formatUser(name) {
  if (!name) {
    return "anonymous";
  }
  return String(name).trim().toLowerCase().replace("admin", "user");
}

module.exports = { formatUser };
