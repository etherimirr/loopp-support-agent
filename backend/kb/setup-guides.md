---
doc_id: setup-guides
title: Getting Started Guides by Plan
tiers: [free, pro, enterprise]
updated: 2026-11-02
---

# Getting Started Guides by Plan

## Free: first workspace setup
<!-- tier: free -->

Create a workspace from the dashboard, invite up to 2 teammates (3 seats total), and install the desktop sync client. Free workspaces cannot use SSO or custom domains. To unlock shared drives larger than 5 GB, upgrade to Pro.

## Pro: Google Workspace SSO
<!-- tier: pro -->

Pro workspaces can enable Sign in with Google. Go to Settings, Security, SSO, choose Google Workspace, and verify your domain with a DNS TXT record. Once verified, you can require Google sign-in for all members. Pro does not support SAML or SCIM.

## Pro: shared drives and storage
<!-- tier: pro -->

Pro includes 1 TB of pooled storage. Create shared drives under Drives, New shared drive. Add storage in 1 TB blocks from Settings, Billing, Add-ons. Storage add-ons are billed monthly.

## Enterprise: SAML SSO and SCIM
<!-- tier: enterprise -->

Enterprise workspaces support SAML 2.0 with Okta, Azure AD (Entra ID), and OneLogin. Upload the identity provider metadata XML under Settings, Security, SAML. Enable SCIM provisioning to create and deactivate users automatically. When SAML is enforced, 2FA is handled by the identity provider.

## Enterprise: audit logs and data residency
<!-- tier: enterprise -->

Audit logs are under Admin, Audit and can be streamed to Splunk or Datadog through the log export integration. Data residency (US, EU, or APAC) is selected at contract signature. Contact your account manager to request a region migration.
