"""One entry point for the three-stage coursework project."""
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
paths=[str(ROOT/'02_文本分析'),str(ROOT/'03_预测与展示')]
sys.path[:0]=paths
os.environ['PYTHONPATH']=os.pathsep.join(paths+[os.environ.get('PYTHONPATH','')])

def main():
    command=sys.argv[1] if len(sys.argv)>1 else 'web'
    if command in {'restore-data','untrack-large'}:
        from research_completion.restoration import restore
        from research_completion.git_largefiles import untrack
        (restore if command=='restore-data' else untrack)()
        return
    if command=='test':
        import unittest
        suite=unittest.defaultTestLoader.discover(str(ROOT/'02_文本分析/topic_analysis/tests'))
        result=unittest.TextTestRunner(verbosity=1).run(suite)
        raise SystemExit(not result.wasSuccessful())
    if command=='topics':
        from topic_analysis.__main__ import main as entry
        sys.argv=[sys.argv[0]]+sys.argv[2:]
        if '--config' not in sys.argv and '--output' not in sys.argv:
            from research_completion.full_corpus import topic_root,prepare_topics
            from research_completion.revised_release import active_data
            if len(sys.argv)>1 and sys.argv[1]=='prepare':
                print(prepare_topics(active_data()));return
            sys.argv+=['--config',str(topic_root()/'effective_config.json')]
    else:
        from research_completion.coursework import main as entry
        sys.argv=[sys.argv[0],{'web':'demo','rebuild':'rebuild','verify':'verify','package':'package'}.get(command,command)]+sys.argv[2:]
    entry()

if __name__=='__main__':main()
