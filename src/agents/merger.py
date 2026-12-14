import re
from typing import List, Dict, Any
from src.agents.models import AgentProposal

class ProposalMerger:
    def __init__(self, allowed_agents: List[str]):
        self.allowed_agents = allowed_agents

    def merge_proposals(self, proposals: List[AgentProposal], request_id: str) -> str:
        """Merge multiple agent proposals into a unified objective, detecting conflicts and duplicates.
        
        Raises ValueError with:
          - "PROPOSAL_CONFLICT" if conflicting actions are detected.
          - "UNKNOWN_AGENT" if an invalid agent ID is found.
        """
        if not proposals:
            raise ValueError("No proposals provided to merge.")

        seen_actions = set()
        deduplicated_actions = []
        
        # Track targets for conflict detection (e.g. files/directories)
        creations = set()
        deletions = set()

        for prop in proposals:
            # 1. Verify Agent Identity
            if prop.agent_id not in self.allowed_agents:
                raise ValueError("UNKNOWN_AGENT")

            action = prop.proposed_action.strip()
            
            # Simple normalization for duplicate detection
            norm_action = re.sub(r'\s+', ' ', action.lower())
            
            # 2. Duplicate Detection
            if norm_action in seen_actions:
                continue
            seen_actions.add(norm_action)
            deduplicated_actions.append(action)

            # 3. Conflict Detection
            # Parse create/write targets vs delete/remove targets
            # Example: "Create a directory MockFolder" vs "Delete directory MockFolder"
            words = norm_action.split()
            # Extract possible targets (alphanumeric names or words)
            targets = [w.strip("'\".") for w in words if len(w) > 3]

            is_create = any(re.search(rf"\b{re.escape(kw)}\b", norm_action) for kw in ("create", "write", "make", "add", "setup"))
            is_delete = any(re.search(rf"\b{re.escape(kw)}\b", norm_action) for kw in ("delete", "remove", "destroy", "clean", "wipe", "rm"))

            for target in targets:
                if is_create:
                    if target in deletions:
                        raise ValueError("PROPOSAL_CONFLICT")
                    creations.add(target)
                if is_delete:
                    if target in creations:
                        raise ValueError("PROPOSAL_CONFLICT")
                    deletions.add(target)

        # Ensure no cross-cutting conflicts between any creation and deletion targets
        intersection = creations.intersection(deletions)
        if intersection:
            raise ValueError("PROPOSAL_CONFLICT")

        # 4. Combine Compatible Proposals
        merged_objective = " AND ".join(deduplicated_actions)
        return merged_objective
