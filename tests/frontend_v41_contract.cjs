// node tests/frontend_v41_contract.cjs
const assert = require('node:assert/strict');
const Module = require('node:module');
const path = require('node:path');
const frontend = path.resolve(__dirname, '../frontend');
const req = Module.createRequire(path.join(frontend, 'package.json'));
const React = req('react');
const { renderToStaticMarkup } = req('react-dom/server');
const { build } = req('esbuild');

async function appExports() {
  const filename = path.join(frontend, 'v41-contract.cjs');
  const bundled = await build({
    stdin: {
      contents: `
        export { normalizeCourseSpec, normalizeCourseSpecInput } from "./utils/courseV4";
        export { courseSpecPayload, courseSpecValues } from "./components/course/CourseSpecFields";
        export { regenerateLessonBlock, listCourseDiscussions } from "./api/client";
        export { CourseLectureBlocks } from "./components/course/CourseLectureBlocks";
        export { CourseLessonDirectory } from "./components/course/CourseLessonDirectory";
        export { CourseTutorPanel } from "./components/CourseTutorPanel";
        export { ExamModeProvider } from "./components/exam/ExamMode";
        export { isRagLesson, RagRetrievalLab } from "./components/course/RagRetrievalLab";
      `,
      resolveDir: path.join(frontend, 'src'),
    },
    bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic',
    external: ['react', 'react/jsx-runtime', 'react-dom'],
    plugins: [{ name: 'router-stub', setup(b) {
      b.onResolve({ filter: /^react-router-dom$/ }, () => ({ path: 'router', namespace: 'stub' }));
      b.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({ loader: 'js', contents: 'import * as React from "react"; export const Link = ({ to, viewTransition, ...props }) => React.createElement("a", { href: to, ...props });' }));
    } }],
  });
  const module = new Module(filename);
  module.filename = filename;
  module.paths = Module._nodeModulePaths(frontend);
  module._compile(bundled.outputFiles[0].text, filename);
  return module.exports;
}

(async () => {
  const app = await appExports();
  for (const [pace, count] of Object.entries({ quick: 4, standard: 6, deep: 8 })) {
    assert.equal(app.courseSpecPayload(app.courseSpecValues({ pace })).target_lessons, count);
  }
  assert.equal(app.normalizeCourseSpec({ pace: 'adaptive', target_lessons: 22 }).target_lessons, 22);
  assert.equal(Object.hasOwn(app.normalizeCourseSpecInput({ pace: 'adaptive', target_lessons: 22 }), 'target_lessons'), false);
  assert.equal(Object.hasOwn(app.courseSpecPayload(app.courseSpecValues({ pace: 'adaptive', target_lessons: 22 })), 'target_lessons'), false);
  assert.equal(app.courseSpecValues({ target_lessons: 3 }).target_lessons, 3);
  assert.equal(app.courseSpecPayload(app.courseSpecValues({ pace: 'custom', target_lessons: 3 })).target_lessons, 3);
  assert.equal(app.courseSpecValues({ target_lessons: 24 }).pace, 'custom');
  assert.equal(app.courseSpecValues({ target_lessons: 24 }).target_lessons, 24);
  assert.equal(app.normalizeCourseSpec({ pace: 'custom', target_lessons: 2 }).target_lessons, 3);
  assert.equal(app.normalizeCourseSpec({ pace: 'custom', target_lessons: 25 }).target_lessons, 24);

  const courseId = 'course + one';
  const lessonId = 'lesson ? one';
  const block = { id: 'block # one', title: '核心概念', block_kind: 'concept_explain', order_index: 1, version: 2, content_md: '测试正文' };
  const lesson = {
    id: lessonId, course_id: courseId, title: '检索增强生成', chapter: ' 检索 ', order_index: 1, objectives: [],
    lecture_blocks: [block],
  };
  const history = { id: 'new', lesson_id: lessonId, block_id: block.id, question: '问题', answer: '回答', created_at: '2026-12-13T01:00:00Z' };
  const calls = [];
  const originalFetch = global.fetch;
  try {
    global.fetch = async (url, init) => {
      calls.push({ url, init });
      if (url.endsWith('/regenerate')) return Response.json(lesson);
      return Response.json({ items: [history, { ...history, id: 'unrelated', lesson_id: 'different' }, { ...history, id: 'empty', answer: ' ' }] });
    };
    const controller = new AbortController();
    const body = { expected_version: 1, mode: 'expand' };
    const updated = await app.regenerateLessonBlock(courseId, lessonId, block.id, body, controller.signal);
    assert.equal(updated.chapter, '检索');
    assert.equal(updated.lecture_blocks[0].version, 2);
    assert.equal(calls[0].url, '/api/courses/course%20%2B%20one/lessons/lesson%20%3F%20one/blocks/block%20%23%20one/regenerate');
    assert.deepEqual(JSON.parse(calls[0].init.body), body);
    assert.equal(calls[0].init.signal, controller.signal);
    assert.deepEqual(await app.listCourseDiscussions(courseId, lessonId), [history]);
    assert.equal(calls[1].url, '/api/courses/course%20%2B%20one/discussions?lesson_id=lesson%20%3F%20one');
    assert.equal((await app.listCourseDiscussions(courseId)).length, 2);
    assert.equal(calls[2].url, '/api/courses/course%20%2B%20one/discussions');
    global.fetch = async () => Response.json({ ...lesson, id: 'different' });
    await assert.rejects(app.regenerateLessonBlock(courseId, lessonId, block.id, body), /课时数据异常/);
  } finally {
    global.fetch = originalFetch;
  }

  const h = React.createElement;
  const renderLocked = child => renderToStaticMarkup(h(app.ExamModeProvider, { initialLocked: true }, child));
  const lockedBlocks = renderLocked(h(app.CourseLectureBlocks, {
    courseId, lessonId, blocks: [block], onLesson() {}, onAsk() {},
  }));
  assert.match(lockedBlocks, /测验进行中，已锁定问答/);
  assert.equal((lockedBlocks.match(/<button[^>]+ disabled=""/g) || []).length, 5);
  const lockedTutor = renderLocked(h(app.CourseTutorPanel, { courseId, lessonId, lessonTitle: lesson.title }));
  assert.match(lockedTutor, /id="course-tutor-body" class="hidden"/);
  assert.equal(app.isRagLesson(lesson), true);
  assert.equal(app.isRagLesson({ ...lesson, title: 'Tragic story' }), false);
  const ragLabHtml = renderToStaticMarkup(h(app.RagRetrievalLab));
  assert.match(ragLabHtml, /RAG 切片与召回实验/);
  assert.match(ragLabHtml, /切片预览/);
  assert.match(ragLabHtml, /关键词召回/);
  const chapterDirHtml = renderToStaticMarkup(h(app.CourseLessonDirectory, {
    courseId,
    v4: true,
    onRefresh() {},
    lessons: [
      { ...lesson, id: 'l1', order_index: 1, chapter: '第一章 检索', status: 'not_started' },
      { ...lesson, id: 'l2', order_index: 2, chapter: null, status: 'not_started' },
    ],
  }));
  assert.match(chapterDirHtml, /第一章 检索/);
  assert.match(chapterDirHtml, /未分章/);
  const flatDirHtml = renderToStaticMarkup(h(app.CourseLessonDirectory, {
    courseId,
    v4: false,
    onRefresh() {},
    lessons: [{ ...lesson, id: 'l1', order_index: 1, chapter: null, status: 'not_started' }],
  }));
  assert.doesNotMatch(flatDirHtml, /未分章/);
  console.log('v4.1 pace, scoped API, lesson identity, chapter directory, RAG lab, and exam lock contracts passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
