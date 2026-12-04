import unittest
from mgx.councils import (AssetCouncil,CouncilMember,CouncilState,transition_council,validate_council)

def council(state=CouncilState.DRAFT):
    funcs=("chair","fundamental","technical","quant","news","liquidity","independent_critic")
    members=tuple(CouncilMember("m"+str(i),fn,"identity"+str(i),"group"+str(i)) for i,fn in enumerate(funcs))
    return AssetCouncil("c1","H01","EURUSD",state,members,"reviewer-id","veto-id")

class CouncilLifecycleTests(unittest.TestCase):
    def test_valid_composition(self):
        self.assertEqual(validate_council(council()),())
    def test_draft_to_assembly_to_active(self):
        c=transition_council(council(),CouncilState.ASSEMBLING)
        c=transition_council(c,CouncilState.ACTIVE_FOR_RESEARCH)
        self.assertEqual(c.state,CouncilState.ACTIVE_FOR_RESEARCH)
    def test_invalid_transition_rejected(self):
        with self.assertRaises(ValueError):
            transition_council(council(),CouncilState.ACTIVE_FOR_RESEARCH)
    def test_reviewer_cannot_be_member(self):
        c=council()
        bad=AssetCouncil(c.council_id,c.hall_id,c.asset_id,c.state,c.members,"identity0",c.veto_identity_id)
        self.assertIn("reviewer_must_be_separate_identity",validate_council(bad))
    def test_duplicate_identity_rejected(self):
        c=council()
        members=list(c.members)
        members[1]=CouncilMember(members[1].member_id,members[1].function,members[0].identity_id,members[1].independence_group)
        bad=AssetCouncil(c.council_id,c.hall_id,c.asset_id,c.state,tuple(members),c.reviewer_identity_id,c.veto_identity_id)
        self.assertIn("shared_identity_across_member_roles",validate_council(bad))
    def test_closed_is_terminal(self):
        c=transition_council(council(),CouncilState.CLOSED)
        with self.assertRaises(ValueError):
            transition_council(c,CouncilState.ASSEMBLING)

if __name__=="__main__": unittest.main()
