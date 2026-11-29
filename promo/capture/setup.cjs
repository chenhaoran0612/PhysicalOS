// One-time demo data: simulated robots of every bundled brand and model, three tasks, their applications.
const {open, shot, HERE} = require('./common.cjs');

(async () => {
  const {browser, page} = await open('#robots');
  await shot(page, '00-robots-empty');
  const made = await page.evaluate(async () => {
    const out = {robots: {}, log: []};
    const catalog = state.sim_catalog;
    const wanted = catalog.profiles.filter(p => p.available && !p.builtin);
    for (const p of wanted) {
      try { out.robots[p.id] = (await api('sims', {profile_id: p.id})).id; } catch (e) { out.log.push(p.id + ': ' + e.message); }
    }
    await refresh(true);
    const robot = id => state.robots.find(r => r.id === out.robots[id]);
    const duckId = (state.duck_kit || {}).profile_id;
    out.duckProfile = duckId;
    out.profiles = wanted.map(p => ({id: p.id, type: p.type, vendor: p.vendor, model: p.model}));

    // Task 1: the duck performs what it learned.
    const shows = state.duck_kit.shows.filter(s => s.packaged);
    out.shows = shows.map(s => ({id: s.id, title: s.title}));
    const duck = robot(duckId);
    const t1 = await api('projects', {name: '展厅迎宾表演', objective: '客人到达时，小黄鸭依次表演学会的节目'});
    const duckSkills = [];
    for (const s of shows.slice(0, 4)) {
      duckSkills.push(await api('skills', {project_id: t1.id, name: s.title, version: '1.0', requires: ['policy.run'], entrypoint: 'duck.' + s.id,
        success_condition: '节目演完', stop_condition: '超时或跌倒', model_ids: [], robot_id: duck.id}));
    }
    const a1 = await api('applications', {project_id: t1.id, name: '迎宾表演', version: '1.0', robot_id: duck.id,
      steps: duckSkills.slice(0, 3).map(k => ({skill_id: k.id, parameters: {}, timeout_s: 120}))});
    await api('task-apps/bind', {project_id: t1.id, application_id: a1.id});
    out.t1 = t1.id; out.a1 = a1.id;

    // Task 2: a quadruped patrols.
    const dogProfile = wanted.find(p => /go2/i.test(p.id)) || wanted.find(p => p.type === 'quadruped');
    const dog = robot(dogProfile.id);
    const offered = (await api('skills/examples', {robot_id: dog.id})).items.map(i => i.example);
    out.offered = offered;
    const t2 = await api('projects', {name: '园区夜间巡检', objective: '每晚十点沿固定路线巡视园区，发现异常拍照上报'});
    const report = await api('skills', {project_id: t2.id, name: '状态自检', version: '1.0', requires: [], entrypoint: 'status_report',
      success_condition: '报告生成', stop_condition: '超时', model_ids: [], robot_id: dog.id}).catch(e => { out.log.push('report: ' + e.message); });
    if (report) {
      const a2 = await api('applications', {project_id: t2.id, name: '夜间巡检', version: '1.0', robot_id: dog.id,
        steps: [{skill_id: report.id, parameters: {}, timeout_s: 60}]}).catch(e => { out.log.push('a2: ' + e.message); });
      if (a2) { await api('task-apps/bind', {project_id: t2.id, application_id: a2.id}); out.a2 = a2.id; }
    }
    out.t2 = t2.id; out.dog = dog.id;

    // Task 3: nothing bound yet.
    out.t3 = (await api('projects', {name: '仓库货架盘点', objective: '机械臂配合移动底盘，逐排扫描货架并核对库存'})).id;
    await refresh(true);
    return out;
  });
  console.log(JSON.stringify(made, null, 1));
  require('fs').writeFileSync(require('path').join(HERE, 'demo-made.json'), JSON.stringify(made, null, 1));
  await shot(page, '01-robots');
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
