// Railway settings for this service, read by the Railway CLI (`railway config plan`
// and `railway config apply`). Pushing this file changes nothing on Railway.
//
// railway.json still sets these for now, so keep the two the same until it is
// removed. Railway stops reading railway.json on 2027-01-01.
//
// Read the plan before applying it. Railway drops a volume mount, and some other
// settings, that this file leaves out, so stop if the plan removes anything.
import { defineRailway, project, service } from "railway/iac";

// The project holds the other goblins too. A named partial only owns the
// service below, so applying this file leaves the other services alone.
export const partial = "wavelength";

export default defineRailway(() => {
  const wavelength = service("wavelength", {
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    healthcheck: "/healthz",
    healthcheckTimeout: 60,
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 3 },
  });

  // Variables stay in Railway: this file never reads or writes them.
  return project("creekmasons-pilot", {
    variables: { managed: false },
    resources: [wavelength],
  });
});
