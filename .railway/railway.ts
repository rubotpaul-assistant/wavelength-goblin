// Railway settings for this service, read by the Railway CLI (`railway config plan`
// and `railway config apply`). Pushing this file changes nothing on Railway.
//
// railway.json still sets these until this file is applied, so keep the two the
// same until then. Railway stops reading railway.json on 2027-01-01.
import { defineRailway, project, service } from "railway/iac";

// The project holds the other goblins too. A named partial only owns the
// service below, so applying this file leaves the rest of the project alone.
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
