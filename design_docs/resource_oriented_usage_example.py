#!/usr/bin/env python3
"""
Tour of the resource-oriented API. Illustration only: it writes to the
domain it connects to, so do not run it as is.
"""

from five9 import Five9AdminClient

# Initialize client (with token or credentials)
# client = Five9AdminClient.from_credentials()
# or: client = Five9AdminClient(domain_id="123", auth_header="Bearer ...")

# ============================================================================
# RESOURCE-ORIENTED API
# ============================================================================

# List and explore campaigns
campaigns = client.campaigns.list(sort="name")
print(f"All campaigns: {campaigns}")

# Get a specific campaign
campaign = client.campaigns.get("1000001")
print(f"Campaign: {campaign}")

# Access nested resources via the campaign object
skills = campaign.skills.list()
print(f"Campaign skills: {skills}")

# Add a skill to the campaign
campaign.skills.add("200001")

# Access campaign dispositions
dispositions = campaign.dispositions.list()
print(f"Campaign dispositions: {dispositions}")

# Get campaign recording settings (singular resource)
recording_settings = client.unofficial.campaigns.recording_settings(campaign.id).get()
print(f"Recording settings: {recording_settings}")

# Update recording settings
recording_settings["recordCalls"] = True
client.unofficial.campaigns.recording_settings(campaign.id).update(recording_settings)

# ============================================================================
# Campaign Profiles (split service path)
# ============================================================================

# List campaign profiles
profiles = client.unofficial.campaign_profiles.list()
print(f"All profiles: {profiles}")

# Get a profile detail (uses contacts/v1 service path)
profile = client.unofficial.campaign_profiles.get("profile_id")
print(f"Profile: {profile}")

# Modify and save the profile (full-object PUT)
profile["fields"].append({"name": "new_field"})
profile.update()

# ============================================================================
# Users with sub-resources
# ============================================================================

# List and explore users
users = client.users.list()
print(f"All users: {users}")

# Get a user
user = client.users.get("EXAMPLEUSERUID000000000000000001")
print(f"User: {user}")

# Access user skills
user_skills = user.skills.list()
print(f"User skills: {user_skills}")

# Add a skill to the user
user.skills.add("200001")

# Access user agent groups
agent_groups = user.agent_groups.list()
print(f"User agent groups: {agent_groups}")

# Get user recording settings
recording = client.unofficial.users.recording_settings(user.id).get()
print(f"User recording: {recording}")

# ============================================================================
# Collections (top-level managers)
# ============================================================================

# Skills
skills = client.skills.list()
skill = client.skills.get("200001")
print(f"Skill: {skill}")

# Dispositions (domain-level)
dispositions = client.dispositions.list()
disposition = client.dispositions.get("disp_id")
print(f"Disposition: {disposition}")

# Variable groups
var_groups = client.variable_groups.list()
print(f"Variable groups: {var_groups}")

# Variables
variables = client.variables.list()
print(f"Variables: {variables}")

# Agent groups
agent_groups_all = client.agent_groups.list()
agent_group = client.agent_groups.get("ag_id")
print(f"Agent group: {agent_group}")

# Access agent group members via the agent group object
members = agent_group.users.list()
print(f"Agent group members: {members}")

