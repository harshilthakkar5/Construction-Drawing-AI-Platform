// Drawing Compare is its own app (deploy/docker-compose.compare.yml), on port 8100 of this machine.
export const COMPARE_URL =
  import.meta.env.VITE_COMPARE_URL ||
  `${window.location.protocol}//${window.location.hostname}:8100`;

/**
 * Open Drawing Compare signed in as this user: the tab opens at once (so no popup
 * blocker steps in) and is sent on with a one-time ticket. Without one it opens
 * plain, and Drawing Compare says to come back through the sidebar link.
 * Resolves false when the ticket was refused, so the caller can say why.
 */
export async function openCompare(
  ticket: () => Promise<{ ticket: string }>,
): Promise<boolean> {
  const tab = window.open("", "_blank");
  if (!tab) {
    window.open(COMPARE_URL, "_blank", "noopener");
    return true;
  }
  tab.opener = null;
  try {
    tab.location.href = `${COMPARE_URL}/sso?ticket=${(await ticket()).ticket}`;
    return true;
  } catch (err) {
    tab.close();
    throw err;
  }
}
