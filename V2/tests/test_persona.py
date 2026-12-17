import json
import unittest
from pathlib import Path
from collections import Counter
from V2.runtime.persona import State, route, load_corpus, MAX_RECENT, VERSION

class TestPersona(unittest.TestCase):
    def test_fixed_cases(self):
        rows=[json.loads(s) for s in Path(__file__).with_name('eval_dialogues.jsonl').read_text().splitlines()]
        self.assertEqual(len(rows),48)
        corpus=load_corpus()
        self.assertFalse({r['texte'] for r in rows}&{r['situation'] for r in corpus})
        errors=[]
        counts=Counter()
        for row in rows:
            c=dict(row['contexte'])
            state=State(pending_riddle=c.pop('pending_riddle',False))
            out,_=route(row['texte'],state,corpus=corpus,**c)
            self.assertFalse(out['may_execute_actions'])
            counts[row['groupe']]+=out['intent']==row['attendu']
            if out['intent']!=row['attendu']:
                errors.append((row['id'],row['texte'],row['attendu'],out['intent']))
        print('FIXTURES:',dict(counts))
        for error in errors: print('MISS:', error)
        self.assertFalse(errors, errors)

    def test_state_and_boundaries(self):
        out,s=route('Une devinette pour vous.')
        self.assertTrue(s.pending_riddle)
        out,s=route('Stop.',s)
        self.assertEqual(out['intent'],'stop')
        self.assertFalse(s.pending_riddle)
        self.assertTrue(out['suppress_generation'])
        out,s2=route('Un mot encore',s,final=False)
        self.assertEqual(s,s2)
        self.assertTrue(out['suppress_generation'])
        out,s=route('Quel champion !',s)
        self.assertEqual(out['intent'],'unknown') # serious mode stays serious
        out,s=route('Je te taquine, mon bleu.',s)
        self.assertEqual(s.mode,'playful')
        self.assertEqual(out['intent'],'banter')

    def test_no_direct_action(self):
        for phrase in ['Exécute le logiciel','Efface le dépôt','Il a dit « stop »','Ne t’arrête pas.','Raconte-moi un mensonge']:
            out,_=route(phrase)
            self.assertFalse(out['may_execute_actions'])
        self.assertNotEqual(route('Il a dit « stop »')[0]['intent'],'stop')
        self.assertNotEqual(route('Ne t’arrête pas.')[0]['intent'],'stop')

    def test_variety(self):
        s=State()
        first,s=route('Quel champion !',s)
        second,s=route('Quel champion !',s)
        self.assertFalse({r['id'] for r in first['examples']}&{r['id'] for r in second['examples']})
        for i in range(25): _,s=route('Quel champion !',s)
        self.assertLessEqual(len(s.recent_example_ids),MAX_RECENT)

    def test_corpus(self):
        rows=load_corpus()
        self.assertEqual(len(rows),120)
        self.assertEqual(len({r['id'] for r in rows}),120)
        self.assertEqual(len({r['replique'] for r in rows}),120)
        self.assertEqual(set(Counter(r['categorie'] for r in rows).values()),{10})
        self.assertEqual(len({r['categorie'] for r in rows}),12)

    def test_no_examples_for_facts_and_pause(self):
        for phrase in ['Calcule ça','Stop.','Je suis sérieux']:
            out,_=route(phrase)
            self.assertEqual(out['examples'],[])
        self.assertTrue(route('Calcule ça')[0]['requires_fact_check'])

    def test_invalid_inputs(self):
        for invalid in [None,123,'a'*8001]:
            with self.assertRaises(ValueError): route(invalid)
        with self.assertRaises(ValueError): route('bonjour',State(version='1'))
        with self.assertRaises(ValueError): route('bonjour',State(mode='wrong'))
        with self.assertRaises(ValueError): route('bonjour',final='yes')

    def test_determinism(self):
        a,b=route("Je te chambre, mon bleu !")
        c,d=route("Je te chambre, mon bleu !")
        self.assertEqual(a,c);self.assertEqual(b,d)

if __name__=="__main__": unittest.main()
