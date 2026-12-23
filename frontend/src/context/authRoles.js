export function isManagementUser(user) {
  return Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));
}

export function landingPath(user) {
  return isManagementUser(user) ? "/dashboard" : "/rent-payments";
}
