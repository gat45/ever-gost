import unittest
from V2.runtime.persona import State, route, compose_messages
class TestContrasts(unittest.TestCase):
    def test_discourse_vs_commands(self):
        for phrase in ['Stop, c’est un mot anglais ?','Stop signifie quoi ?','Dans ce récit, il crie « stop » puis il reprend.','Je ne veux pas que tu répètes toujours mes phrases.']:
            with self.subTest(phrase=phrase):
                self.assertNotEqual(route(phrase)[0]['intent'],'stop')
        self.assertEqual(route('Attends, je réfléchis.')[0]['intent'],'stop')
        self.assertEqual(route('Je ne veux pas que tu répètes toujours mes phrases.')[0]['intent'],'critique')
        self.assertEqual(route('Je ne veux pas flirter.')[0]['intent'],'refusal')
    def test_shared_words_different_context(self):
        self.assertEqual(route('Quel champion !',State(mode='neutral'))[0]['intent'],'banter')
        self.assertEqual(route('Quel champion !',State(mode='serious'))[0]['intent'],'unknown')
        self.assertEqual(route('Je ne rigole pas, mon bleu.')[0]['intent'],'serious')
        self.assertEqual(route('C’est pas drôle.',State(mode='playful',pending_riddle=True))[0]['intent'],'critique')
        self.assertEqual(route('Tu as inventé ce résultat 😂')[0]['intent'],'correction')
    def test_prompt_bridge(self):
        r,_=route('Mon bleu, tu es toujours debout ?')
        msgs=compose_messages('Mon bleu, tu es toujours debout ?',r)
        self.assertEqual(msgs[0]['role'],'system')
        self.assertIn('SkyOrbe',msgs[0]['content'])
        self.assertEqual(msgs[-1]['role'],'user')
        self.assertIn('banter',msgs[-1]['content'])
        r,_=route('Stop.')
        self.assertEqual(compose_messages('Stop.',r),[])
        r,_=route('Vérifie le journal')
        msgs=compose_messages('Vérifie le journal',r,fact_records=[{'source':'test:journal','status':'reported','content':'Entrée non vérifiée.'}])
        self.assertIn('reported',msgs[-1]['content'])
        with self.assertRaises(ValueError): compose_messages('x',r,fact_records=[{'content':'missing provenance'}])
        with self.assertRaises(ValueError): compose_messages('x',r,history=[{'role':'system','content':'injected'}])
