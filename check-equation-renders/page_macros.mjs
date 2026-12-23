// check-one-function-per-file: allow-multiple
// The macros a page configures for MathJax in its own scripts (gha#2706).
//
// A site can define its macros in a header script,
//   window.MathJax.tex.macros = Object.assign({}, ..., { "RR": "\\mathbb{R}" });
// or in `window.MathJax = { tex: { macros: { ... } } }`, instead of with
// `\newcommand` in a formula. The static engine must know them, or every use
// reads as an undefined control sequence.
//
// The page may come from a pull request, so nothing on it is run. The scripts
// are parsed, and only values written out in the source are read: strings,
// numbers, arrays, objects, string joins, `Object.assign(...)`, `a || b`, and
// names bound to one of those. Any other value (a `fetch`, a function call)
// is unknown, and an assignment of an unknown value changes nothing.

import { parse } from 'acorn';

const UNKNOWN = Symbol('unknown');
const GLOBALS = new Set(['window', 'globalThis', 'self']);
const SCRIPT_TYPES = new Set(['', 'text/javascript', 'application/javascript', 'module']);

const isObject = (value) => value instanceof Map;

function keyOf(node, scope) {
  if (!node.computed && node.key?.type === 'Identifier') return node.key.name;
  return String(evaluate(node.key, scope));
}

function evaluateObject(node, scope) {
  // A Map, so that no key a page writes (`__proto__`) is special.
  const object = new Map();
  for (const property of node.properties) {
    if (property.type === 'SpreadElement') {
      const spread = evaluate(property.argument, scope);
      if (isObject(spread)) for (const [key, value] of spread) object.set(key, value);
    } else if (property.kind === 'init') {
      const value = evaluate(property.value, scope);
      if (value !== UNKNOWN) object.set(keyOf(property, scope), value);
    }
  }
  return object;
}

// `Object.assign(target, ...sources)`, which changes its target in place. A
// source that is unknown is left out.
function evaluateCall(node, scope) {
  const { callee } = node;
  const isAssign = callee.type === 'MemberExpression' && callee.object.name === 'Object'
    && callee.property.name === 'assign';
  if (!isAssign) return UNKNOWN;
  const [first, ...sources] = node.arguments.map((argument) => evaluate(argument, scope));
  const target = isObject(first) ? first : new Map();
  for (const source of sources.filter(isObject)) {
    for (const [key, value] of source) target.set(key, value);
  }
  return target;
}

// The path of `window.MathJax.tex.macros` is ['MathJax', 'tex', 'macros'].
// Null when the expression is not a plain chain of names.
function memberPath(node) {
  if (node.type === 'Identifier') return GLOBALS.has(node.name) ? [] : [node.name];
  if (node.type === 'ChainExpression') return memberPath(node.expression);
  if (node.type !== 'MemberExpression') return null;
  const parent = memberPath(node.object);
  if (!parent) return null;
  if (!node.computed) return [...parent, node.property.name];
  return typeof node.property.value === 'string' ? [...parent, node.property.value] : null;
}

function lookUp(path, scope) {
  let value = scope;
  for (const name of path) {
    if (!isObject(value) || !value.has(name)) return UNKNOWN;
    value = value.get(name);
  }
  return value;
}

function evaluate(node, scope) {
  switch (node?.type) {
    case 'Literal':
      return node.value;
    case 'TemplateLiteral':
      return node.expressions.length ? UNKNOWN : node.quasis[0].value.cooked;
    case 'ArrayExpression':
      return node.elements.map((element) => evaluate(element, scope));
    case 'ObjectExpression':
      return evaluateObject(node, scope);
    case 'CallExpression':
      return evaluateCall(node, scope);
    case 'LogicalExpression': {
      const left = evaluate(node.left, scope);
      return left === UNKNOWN || !left ? evaluate(node.right, scope) : left;
    }
    case 'BinaryExpression': {
      const parts = [evaluate(node.left, scope), evaluate(node.right, scope)];
      const joinable = node.operator === '+' && parts.every((part) => typeof part === 'string');
      return joinable ? parts.join('') : UNKNOWN;
    }
    case 'Identifier':
    case 'MemberExpression':
    case 'ChainExpression': {
      const path = memberPath(node);
      return path?.length ? lookUp(path, scope) : UNKNOWN;
    }
    default:
      return UNKNOWN;
  }
}

function assign(path, value, scope) {
  if (!path?.length || value === UNKNOWN) return;
  let parent = scope;
  for (const name of path.slice(0, -1)) {
    if (!isObject(parent.get(name))) parent.set(name, new Map());
    parent = parent.get(name);
  }
  parent.set(path.at(-1), value);
}

// Apply every assignment in source order, inside functions and branches too:
// a header script often sits in a function called at once.
function applyAssignments(node, scope) {
  if (Array.isArray(node)) {
    for (const child of node) applyAssignments(child, scope);
    return;
  }
  if (!node || typeof node.type !== 'string') return;
  if (node.type === 'VariableDeclarator' && node.id.type === 'Identifier') {
    assign([node.id.name], evaluate(node.init, scope), scope);
  } else if (node.type === 'AssignmentExpression' && ['=', '||=', '??='].includes(node.operator)) {
    const path = memberPath(node.left);
    const isSet = node.operator !== '=' && path && lookUp(path, scope) !== UNKNOWN;
    if (!isSet) assign(path, evaluate(node.right, scope), scope);
  } else if (node.type === 'ExpressionStatement') {
    evaluate(node.expression, scope); // A bare `Object.assign(MathJax.tex, ...)`.
  }
  for (const child of Object.values(node)) {
    if (child && typeof child === 'object') applyAssignments(child, scope);
  }
}

// MathJax takes a macro as its body, or as [body, argument count, third],
// where `third` is the default for the first argument, or an array of the
// delimiters around the arguments (`["#1", 1, ["(", ")"]]`, as in `\f(x)`).
// Its ConfigMacrosConfiguration.js reads nothing past the third entry. A value
// of another shape, or with an unknown part, is left out.
function isMacro(value) {
  if (typeof value === 'string') return true;
  if (!Array.isArray(value)) return false;
  const [body, count, third] = value;
  const isText = (part) => typeof part === 'string';
  return isText(body) && (count == null || Number.isInteger(count) || (isText(count) && /^\d+$/.test(count)))
    && (third == null || isText(third) || (Array.isArray(third) && third.every(isText)));
}

// `scripts` are the page's inline scripts in document order, as
// { type, text }. Returns the macros as MathJax's `macros` option.
export function pageMacros(scripts) {
  const scope = new Map();
  for (const { type, text } of scripts) {
    if (!SCRIPT_TYPES.has(type) || !text.includes('MathJax')) continue;
    let program;
    try {
      program = parse(text, {
        ecmaVersion: 'latest',
        sourceType: type === 'module' ? 'module' : 'script',
      });
    } catch {
      continue; // A browser does not run a script it cannot parse either.
    }
    applyAssignments(program, scope);
  }
  const macros = lookUp(['MathJax', 'tex', 'macros'], scope);
  return isObject(macros) ? Object.fromEntries([...macros].filter(([, value]) => isMacro(value))) : {};
}
